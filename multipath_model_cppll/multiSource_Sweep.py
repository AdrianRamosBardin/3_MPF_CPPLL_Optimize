"""Jitter contribution of each noise source: one simulation per source, only that source noisy.

    python multiSource_Sweep.py                         # settings below
    python multiSource_Sweep.py --cycles 20000 --sources REF VCO PFD FULL --seeds 0 1 2
    python multiSource_Sweep.py --mode fractional       # MASH + MPFB on (adds quantization noise)

Integer mode (default): Divide_N = int(Divide_N) and the MASH is never enabled, so the MPFB
accumulator never runs (pSel = xtend = 0): no quantization noise, only the swept block's noise.

Outputs per point: msrc_<SOURCE>[_s<seed>].csv/.json (see common/helpers/run_top.py), and a table
of RMS jitter / phase-noise levels per source (also saved to msrc_summary.json). The NONE point must
show no noise (numerical floor); the quadrature sum of the single sources should match FULL.
"""
import argparse
import json
import math
import os
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed

TOP      = "mpfb_model_cppll_Pxtn"      # or "mpfb_model_cppll_sPxtn"
MODE     = "integer"                    # "integer" | "fractional"
CYCLES   = 50_000                       # reference cycles per point
SEEDS    = [0]                          # noise_seed_master values (several -> Monte-Carlo average)
# Noise sources (noiseEn_<SOURCE>); DIV is not listed: lo_divider_ideal (used by the MPFB tops) has no noise
SOURCES  = ["NONE", "REF", "VCO", "CP", "FLT", "PFD", "MPFB", "FULL"]
OVERRIDES = {}                          # common parameter overrides, e.g. {"multpfb_order": 6}

ALL_BLOCKS = ("REF", "VCO", "CP", "FLT", "PFD", "DIV", "MPFB")
BANDS = [(1e5, 1e6), (1e6, 1e7), (1e7, 1e8)]       # L(f) band averages
JIT_BAND = (1e4, 1e8)                               # integrated RMS jitter band


# ---- phase-noise metrics from VCO edge timestamps [as] ----
def phase_noise(stamps_as, skip_s=5e-6, nperseg=1 << 18):
    """f [Hz], single-sideband L(f) [dBc/Hz], f0 [Hz] (linear-detrended phase error, Welch/Hann)."""
    import numpy as np
    from scipy.signal import welch
    t = np.asarray(stamps_as)
    t = t[t > skip_s * 1e18].astype(np.float64) * 1e-18
    k = np.arange(len(t), dtype=np.float64)
    a, b = np.polyfit(k, t, 1)
    f0 = 1.0 / a
    ph = 2 * np.pi * f0 * (t - (a * k + b))
    f, sp = welch(ph, fs=f0, window="hann", nperseg=min(nperseg, len(ph)), detrend="linear")
    return f, 10 * np.log10(np.maximum(sp / 2, 1e-300)), f0


def band_level(f, L, lo, hi):
    import numpy as np
    m = (f >= lo) & (f < hi)
    return float(10 * np.log10(np.mean(10 ** (L[m] / 10))))


def integrated_jitter(f, L, f0, lo, hi):
    import numpy as np
    m = (f >= lo) & (f < hi)
    return float(np.sqrt(2 * np.sum(10 ** (L[m] / 10)) * (f[1] - f[0])) / (2 * np.pi * f0))


def point_overrides(source, seed, mode, base):
    ov = dict(base)
    ov["noiseEn_ALL"] = source != "NONE"
    for b in ALL_BLOCKS:
        ov["noiseEn_" + b] = source in (b, "FULL")
    ov["noise_seed_master"] = seed
    if mode == "integer":
        from config.parameters import parameters
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            ov.setdefault("Divide_N", float(int(parameters(overrides=dict(base) or None).Divide_N)))
    return ov


def run_point(top, source, seed, mode, cycles, base):
    os.environ["JENKINS_HOME"] = "1"            # no tqdm bars from parallel workers
    try:
        import contextlib, io
        from common.helpers.run_top import run_top
        mod = __import__(top)
        ov = point_overrides(source, seed, mode, base)
        name = f"msrc_{source}" + (f"_s{seed}" if seed else "")
        # integer mode: MASH enable time (1 s) far beyond the end of the simulation -> never enabled
        mash_s = 1.0 if mode == "integer" else 2.5e-6
        with contextlib.redirect_stdout(io.StringIO()):
            stamps, meta = run_top(mod.cppll_top, overrides=ov, cycles=cycles, file_name=name,
                                   mash_enable_s=mash_s)
        import numpy as np
        f, L, f0 = phase_noise(np.frombuffer(stamps, dtype=np.int64))
        res = {"source": source, "seed": seed, "file": meta["file"], "wall_s": meta["wall_s"],
               "f0": f0, "N": f0 / meta["REF_freq"],
               "jitter_fs": 1e15 * integrated_jitter(f, L, f0, *JIT_BAND),
               "bands_dB": [band_level(f, L, lo, hi) for lo, hi in BANDS]}
        return res, None
    except Exception:
        return {"source": source, "seed": seed}, traceback.format_exc()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--top", default=TOP)
    ap.add_argument("--mode", choices=["integer", "fractional"], default=MODE)
    ap.add_argument("--cycles", type=int, default=CYCLES)
    ap.add_argument("--sources", nargs="*", default=SOURCES)
    ap.add_argument("--seeds", nargs="*", type=int, default=SEEDS)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    args = ap.parse_args()

    pts = [(s, seed) for s in args.sources for seed in args.seeds]
    print(f"[MULTISOURCE] {args.top}, {args.mode} mode, {args.cycles} cycles, {len(pts)} points")
    t0 = time.perf_counter()
    results = []
    with ProcessPoolExecutor(max_workers=max(1, min(args.workers, len(pts)))) as pool:
        futs = [pool.submit(run_point, args.top, s, seed, args.mode, args.cycles, OVERRIDES) for s, seed in pts]
        for fut in as_completed(futs):
            res, err = fut.result()
            if err:
                print(f"  {res['source']} seed {res['seed']}: FAILED\n{err}")
            else:
                print(f"  {res['source']:5s} seed {res['seed']}: done ({res['wall_s']:.0f} s)")
                results.append(res)

    # ---- table: mean over seeds ----
    hdr = "".join(f"  L {lo/1e6:g}-{hi/1e6:g}MHz" for lo, hi in BANDS)
    print(f"\nRMS jitter integrated {JIT_BAND[0]:g}-{JIT_BAND[1]:g} Hz, L(f) band averages [dBc/Hz]")
    print(f"{'source':7s} {'jitter [fs]':>12s} {'share':>7s}{hdr}")
    by = {}
    for r in results:
        by.setdefault(r["source"], []).append(r)
    mean = {s: (sum(r["jitter_fs"] for r in rs) / len(rs),
                [10 * math.log10(sum(10 ** (r["bands_dB"][i] / 10) for r in rs) / len(rs)) for i in range(len(BANDS))])
            for s, rs in by.items()}
    singles = [s for s in mean if s not in ("NONE", "FULL")]
    tot2 = sum(mean[s][0] ** 2 for s in singles)
    for s in args.sources:
        if s not in mean:
            continue
        j, bands = mean[s]
        share = f"{100 * j**2 / tot2:6.1f}%" if s in singles and tot2 > 0 else "      "
        print(f"{s:7s} {j:12.1f} {share:>7s}" + "".join(f"{b:15.1f}" for b in bands))
    if singles:
        print(f"{'RSS':7s} {math.sqrt(tot2):12.1f}   (quadrature sum of the single sources; compare with FULL)")

    with open("msrc_summary.json", "w") as fh:
        json.dump({"top": args.top, "mode": args.mode, "cycles": args.cycles, "overrides": OVERRIDES,
                   "jit_band": JIT_BAND, "bands": BANDS, "results": results}, fh, indent=2)
    print(f"\nDone in {time.perf_counter() - t0:.0f} s. Summary: msrc_summary.json")


if __name__ == "__main__":
    main()
