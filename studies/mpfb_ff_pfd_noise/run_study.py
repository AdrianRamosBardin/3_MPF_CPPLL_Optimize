"""Study: contribution of the MPFB output flip-flops (and of the PFDs) to the PLL output noise vs MPFB order.

Does NOT modify the code base: it imports the Pxtn top and selects which flip-flops are noisy by wrapping
`multipath_selector.out_jitter_FF` / `retim_jitter_FF` at runtime (only inside this process).

Integer mode: Divide_N = int(Divide_N) and the MASH is never enabled -> the MPFB accumulator (clocked
with i_ce = MASH valid) never runs, pSel = xtend = 0, every path takes the same retimed divider edge.
No quantization noise: the only noise is that of the block(s) enabled in each case.

    python studies/mpfb_ff_pfd_noise/run_study.py            # all cases, all cores
    python studies/mpfb_ff_pfd_noise/run_study.py --quick    # few cases, short runs (smoke test)

Results: out/results.json (+ timestamps out/<case>.npy); analyse with report.py.
"""
import argparse
import io
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import redirect_stdout

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SIM_DIR = os.path.join(ROOT, "multipath_model_cppll")
OUT = os.path.join(HERE, "out")

# Explicit settings, independent of the (possibly locally edited) defaults in parameters.py
BASE = {
    "noiseEn_ALL": True,
    "noiseEn_REF": False, "noiseEn_VCO": False, "noiseEn_CP": False, "noiseEn_FLT": False,
    "noiseEn_PFD": False, "noiseEn_DIV": False, "noiseEn_MPFB": False,
    "retim_sigma_rel": 0.0, "output_FF_sigma_rel": 0.0, "CP_sigma_rel": 0.0,   # no static mismatch
    "SDM_order": 1,
    "noise_impl": "buffered",
    "seed_mode": "derived",
}


# ------------------------------------------------------------------------------------------------
def simulate(case, cycles):
    """Run one case in this (worker) process. Returns timestamps [as] and info."""
    sys.path.insert(0, SIM_DIR)
    os.environ["JENKINS_HOME"] = "1"                    # no tqdm bar
    
    with redirect_stdout(io.StringIO()):
        from myhdl import Signal, always, block, delay, instance, instances, now
        import models.multipath_selector as ms
        import mpfb_model_cppll_Pxtn as top
        from config.parameters import parameters
        from config.config import config
        from models.ref_clk import ref_model
        from common.helpers.driver import driver
        from common.helpers.seeds import used_seeds

    # --- choose noisy flip-flops (wrappers live only in this worker process) ---
    out_ids = case.get("out_ff")         # None = all output FFs noisy (if MPFB noise on), list = only those
    retim_noise = case.get("retim_ff", False)
    orig_out, orig_ret = ms.out_jitter_FF, ms.retim_jitter_FF

    @block
    def out_jitter_FF(cfg, noiseEn, ID, i_D, i_clk, o_Q):
        en = noiseEn and (out_ids is None or ID in out_ids)
        return orig_out(cfg, en, ID, i_D, i_clk, o_Q)

    @block
    def retim_jitter_FF(cfg, noiseEn, ID, i_D, i_clk, o_Q):
        return orig_ret(cfg, noiseEn and retim_noise, ID, i_D, i_clk, o_Q)

    ms.out_jitter_FF, ms.retim_jitter_FF = out_jitter_FF, retim_jitter_FF

    # --- PFD: only some paths noisy? (wrap PFD_model used by the top) ---
    pfd_ids = case.get("pfd")
    if pfd_ids is not None:
        orig_pfd = top.PFD_model

        @block
        def PFD_model(cfg, noiseEN, i_ref, i_clk_feedback, o_up, o_dwn, ID):
            return orig_pfd(cfg=cfg, noiseEN=noiseEN and ID in pfd_ids, i_ref=i_ref,
                            i_clk_feedback=i_clk_feedback, o_up=o_up, o_dwn=o_dwn, ID=ID)
        top.PFD_model = PFD_model

    ov = dict(BASE)
    ov.update(case["overrides"])
    with redirect_stdout(io.StringIO()):
        p0 = parameters(overrides={k: v for k, v in ov.items() if k != "Divide_N"})
        ov.setdefault("Divide_N", float(int(p0.Divide_N)))          # integer mode
        cfg = config(parameters(overrides=ov))
    param = cfg.param

    stamps = []

    @block
    def tb():
        clk, vco, mash_en = Signal(bool(0)), Signal(bool(0)), Signal(bool(0))   # MASH never enabled
        i_ref = ref_model(cfg=cfg, noiseEn=param.noise_on("REF"), o_clk=clk)
        i_top = top.cppll_top(cfg=cfg, i_ref_clk=clk, o_vco_clk_p=vco, i_MASH_en=mash_en)
        i_drv = driver(i_clk=clk, i_SIMULATION_CYCLES=cycles)

        @always(vco.posedge)
        def rec():
            stamps.append(now())
        return instances()

    with redirect_stdout(io.StringIO()):
        t = tb()
    seeds = used_seeds()
    M = param.multpfb_order
    info = {
        "M": M,
        "Divide_N": param.Divide_N,
        "noise_sources": sum(seeds.values()),
        "duplicate_seeds": sum(n - 1 for n in seeds.values() if n > 1),
        "out_ff_seeds": [int(s) for s in param.output_FF_Nseed[:M]],
        "cp_weights": [float(x) / float(param.Icp) for x in param.Icp_mismatch_weighted_vect],
        "VCO_freq": param.VCO_freq_expected,
        "REF_freq": param.REF_freq,
    }
    t.config_sim(trace=False)
    t0 = time.perf_counter()
    with redirect_stdout(io.StringIO()):
        t.run_sim()
    info["wall_s"] = time.perf_counter() - t0
    t.quit_sim()
    return np.asarray(stamps, dtype=np.int64), info


# ------------------------------------------------------------------------------------------------
def metrics(stamps, ref_freq, skip_s=5e-6):
    """Phase noise / jitter of the VCO edges (linear-detrended phase error)."""
    t = stamps[stamps > skip_s * 1e18].astype(np.float64) * 1e-18
    k = np.arange(len(t), dtype=np.float64)
    a, b = np.polyfit(k, t, 1)                  # t ~ a*k + b
    T0 = a
    f0 = 1.0 / T0
    err = t - (a * k + b)                       # timing error [s]
    ph = 2 * np.pi * f0 * err

    # edges per ref cycle must be an exact integer (integer mode, no MASH)
    from scipy.signal import welch
    nper = 1 << 18
    f, s = welch(ph, fs=f0, window="hann", nperseg=min(nper, len(ph)), noverlap=None, detrend="linear")
    L = 10 * np.log10(np.maximum(s / 2, 1e-300))

    def band(lo, hi):
        m = (f >= lo) & (f < hi)
        return float(10 * np.log10(np.mean(10 ** (L[m] / 10))))

    def jit(lo, hi):
        m = (f >= lo) & (f < hi)
        df = f[1] - f[0]
        return float(np.sqrt(2 * np.sum(10 ** (L[m] / 10)) * df) / (2 * np.pi * f0))

    return {
        "f0": f0,
        "N_measured": f0 / ref_freq,
        "rms_jitter_fs": float(np.std(err) * 1e15),
        "jit_100k_100M_fs": jit(1e5, 1e8) * 1e15,
        "L_inband_dB": band(2e5, 1e6),          # in-band plateau (loop BW ~3.7 MHz)
        "L_1M_3M_dB": band(1e6, 3e6),
        "L_10M_30M_dB": band(1e7, 3e7),
        "L_100M_300M_dB": band(1e8, 3e8),
        "f": f[f < 1e9][::4].tolist(),          # decimated spectrum for plots
        "L": L[f < 1e9][::4].tolist(),
    }


def run_case(case, cycles):
    try:
        stamps, info = simulate(case, cycles)
        np.save(os.path.join(OUT, case["name"] + ".npy"), stamps)
        m = metrics(stamps, info["REF_freq"])
        return {**case, **info, **m, "error": None}
    except Exception as e:
        import traceback
        return {**case, "error": traceback.format_exc()}


# ------------------------------------------------------------------------------------------------
def build_cases(quick):
    cases = []
    Ms = [5, 8] if quick else [4, 5, 6, 7, 8, 9, 10]
    seeds = [0] if quick else [0, 1, 2]

    def add(group, name, ov, **kw):
        cases.append({"group": group, "name": name, "overrides": ov, **kw})

    add("noiseless", "noiseless_M5", {"multpfb_order": 5})
    for M in Ms:
        for s in seeds:
            # all output FFs noisy, independent seeds
            add("ff_all", f"ff_all_M{M}_s{s}", {"multpfb_order": M, "noiseEn_MPFB": True, "noise_seed_master": s},
                out_ff=None)
            # all PFDs noisy
            add("pfd_all", f"pfd_all_M{M}_s{s}", {"multpfb_order": M, "noiseEn_PFD": True, "noise_seed_master": s})
    for M in ([5] if quick else [5, 8]):
        for s in seeds:
            # reference: all output FFs share ONE seed -> fully correlated jitter = a single FF driving all paths
            add("ff_corr", f"ff_corr_M{M}_s{s}",
                {"multpfb_order": M, "noiseEn_MPFB": True, "seed_mode": "manual",
                 "output_FF_Nseed": [777] * 16, "noise_seed_offset": 1000 * s}, out_ff=None)
        for k in range(M):
            for s in (seeds[:1] if quick else seeds[:2]):
                add("ff_single", f"ff_single_M{M}_k{k}_s{s}",
                    {"multpfb_order": M, "noiseEn_MPFB": True, "noise_seed_master": s}, out_ff=[k], ff=k)
                if M == 5:
                    add("pfd_single", f"pfd_single_M{M}_k{k}_s{s}",
                        {"multpfb_order": M, "noiseEn_PFD": True, "noise_seed_master": s}, pfd=[k], ff=k)
    if quick:
        cases = cases[:6]
    return cases


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cycles", type=int, default=20_000)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default=None, help="run only groups (comma separated)")
    args = ap.parse_args()
    if args.quick:
        args.cycles = min(args.cycles, 2000)

    os.makedirs(OUT, exist_ok=True)
    cases = build_cases(args.quick)
    if args.only:
        cases = [c for c in cases if c["group"] in args.only.split(",")]
    res_path = os.path.join(OUT, "results.json")
    results = {}
    if os.path.exists(res_path) and not args.quick:
        results = {r["name"]: r for r in json.load(open(res_path)) if not r.get("error")}
    todo = [c for c in cases if c["name"] not in results]
    print(f"{len(cases)} cases ({len(todo)} to run), {args.cycles} ref cycles, {args.workers} workers")

    t0 = time.perf_counter()
    # max_tasks_per_child=1: every case gets a fresh process (the FF/PFD wrappers patch module globals)
    with ProcessPoolExecutor(max_workers=max(1, min(args.workers, len(todo) or 1)), max_tasks_per_child=1) as pool:
        futs = [pool.submit(run_case, c, args.cycles) for c in todo]
        for n, fut in enumerate(as_completed(futs), 1):
            r = fut.result()
            results[r["name"]] = r
            if r["error"]:
                print(f"[{n}/{len(todo)}] {r['name']}: FAILED\n{r['error']}")
            else:
                print(f"[{n}/{len(todo)}] {r['name']:24s} L_inband {r['L_inband_dB']:8.2f} dBc/Hz  "
                      f"jit {r['jit_100k_100M_fs']:7.2f} fs  N={r['N_measured']:.6f}  dup_seeds={r['duplicate_seeds']}  "
                      f"({r['wall_s']:.0f} s)")
            json.dump(list(results.values()), open(res_path, "w"))
    print(f"done in {time.perf_counter() - t0:.0f} s -> {os.path.relpath(res_path, ROOT)}")


if __name__ == "__main__":
    main()
