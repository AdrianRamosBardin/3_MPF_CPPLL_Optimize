"""Parameter sweep: runs every combination of `sweeps` in parallel (one worker per CPU core).

    python paramSweep.py                 # settings below
    python paramSweep.py --cycles 20000 --workers 8 --no-noise

Each point writes <name>.csv + <name>.json (see common/helpers/run_top.py); a summary of all
points is written to sweep_summary.json. A failing point is reported and does not stop the others.
Monte-Carlo: add "noise_seed_master": [0, 1, 2, ...] to `sweeps`.
"""
import argparse
import json
import os
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import product

TOP = "mpfb_model_cppll_sweep_sPxtn"        # or "mpfb_model_cppll_sweep_Pxtn"

sweeps = {
    "multpfb_order"     : [4, 5, 6, 7, 8, 9, 10],
    "SDM_order"         : [1, 2, 3],
}
'''
sweeps = {
    "CP_sigma_rel"      : [0.1/100, 0.2/100, 0.3/100, 0.4/100, 0.5/100, 0.6/100, 0.7/100, 0.8/100, 0.9/100, 1.0/100],
}
sweeps = {
    "noise_seed_master" : list(range(8)),     # Monte-Carlo: 8 noise realisations
}
'''

NOISE_ON = True             # noiseEn_ALL for every point (unless swept / overridden)
CYCLES   = None             # None -> default of the top (SIMULATION_CYCLES in the top file)


def _run_point(top, overrides, cycles):
    """Worker: import the top, run one point. Returns (overrides, meta | None, error | None)."""
    os.environ["JENKINS_HOME"] = "1"            # no tqdm progress bars from parallel workers
    try:
        mod = __import__(top)
        kwargs = {} if cycles is None else {"cycles": cycles}
        meta = mod.runSim(None, overrides, **kwargs)
        return overrides, meta, None
    except Exception:
        return overrides, None, traceback.format_exc()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--top", default=TOP)
    ap.add_argument("--cycles", type=int, default=CYCLES)
    ap.add_argument("--noise", action=argparse.BooleanOptionalAction, default=NOISE_ON)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    args = ap.parse_args()

    keys = list(sweeps)
    points = []
    for values in product(*sweeps.values()):
        ov = dict(zip(keys, values))
        ov.setdefault("noiseEn_ALL", args.noise)
        points.append(ov)

    workers = max(1, min(args.workers, len(points)))
    print(f"[SWEEP] {args.top}: {len(points)} points on {workers} workers")
    t0 = time.perf_counter()
    results = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_run_point, args.top, ov, args.cycles) for ov in points]
        for n, fut in enumerate(as_completed(futs), 1):
            ov, meta, err = fut.result()
            label = ", ".join(f"{k}={v}" for k, v in ov.items())
            if err:
                print(f"[{n}/{len(points)}] FAILED  {label}\n{err.strip().splitlines()[-1]}")
            else:
                print(f"[{n}/{len(points)}] done    {label}  ({meta['wall_s']:.1f} s)")
            results.append({"overrides": ov, "file": meta and meta["file"], "wall_s": meta and meta["wall_s"],
                            "error": err and err.strip().splitlines()[-1]})
    wall = time.perf_counter() - t0

    with open("sweep_summary.json", "w") as f:
        json.dump({"top": args.top, "sweeps": sweeps, "cycles": args.cycles, "wall_s": round(wall, 1),
                   "points": results}, f, indent=2)
    nfail = sum(1 for r in results if r["error"])
    print(f"All simulations completed in {wall:.1f} s ({nfail} failed). Summary: sweep_summary.json")


if __name__ == "__main__":
    main()
