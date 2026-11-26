"""Benchmark + golden-reference harness for the MPF-CPPLL myhdl simulation.

Examples (run from the project root):
    # create goldens (do this once, on the unoptimized code)
    python bench/bench_sim.py --top Pxtn  --cycles 2000 --save-golden
    python bench/bench_sim.py --top Pxtn  --cycles 2000 --noise --save-golden

    # after a change: re-run and compare bit-exactly against the golden
    python bench/bench_sim.py --top Pxtn --cycles 2000 --noise --check

    # profile
    python bench/bench_sim.py --top sPxtn --cycles 500 --profile
"""
import argparse
import cProfile
import io
import json
import os
import pstats
import random
import sys
import time
from contextlib import redirect_stdout

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM_DIR = os.path.join(ROOT, "multipath_model_cppll")
GOLDEN_DIR = os.path.join(ROOT, "bench", "golden")
OUT_DIR = os.path.join(ROOT, "bench", "out")
RESULTS_MD = os.path.join(ROOT, "bench", "results.md")

TOPS = {
    "Pxtn": "mpfb_model_cppll_Pxtn",          # pulse-extension MPFB (multipath_feedback V1)
    "sPxtn": "mpfb_model_cppll_sweep_sPxtn",  # smart pulse-extension MPFB (V2, used by paramSweep.py)
}


def build_and_run(top, cycles, noise, overrides, profile, noise_impl="legacy", seed_mode="manual"):
    sys.path.insert(0, SIM_DIR)
    os.environ.setdefault("JENKINS_HOME", "1")  # disables the tqdm progress bar in driver()
    random.seed(0)  # sPxtn top uses the global `random` module

    quiet = io.StringIO()
    with redirect_stdout(quiet):
        from myhdl import block, instance, delay, Signal, instances, always, now
        mod = __import__(TOPS[top])
        from config.parameters import parameters
        from config.config import config
        from models.ref_clk import ref_model
        from common.helpers.driver import driver

        ov = dict(overrides)
        ov.setdefault("noise_impl", noise_impl)
        ov.setdefault("seed_mode", seed_mode)
        if noise:
            ov["noiseEn_ALL"] = True
        cfg = config(parameters(overrides=ov or None))
        param = cfg.param

    stamps = []

    @block
    def tb():
        clk = Signal(bool(0))
        vco = Signal(bool(0))
        mash_en = Signal(bool(0))

        @instance
        def stim():
            yield delay(int(2.5e-6 * param.TIME_UNIT))
            mash_en.next = 1

        inst_ref = ref_model(cfg=cfg, noiseEn=param.noise_on("REF"), o_clk=clk)
        inst_top = mod.cppll_top(cfg=cfg, i_ref_clk=clk, o_vco_clk_p=vco, i_MASH_en=mash_en)
        inst_drv = driver(i_clk=clk, i_SIMULATION_CYCLES=cycles)

        @always(vco.posedge)
        def record():
            stamps.append(now())

        return instances()

    t = tb()
    t.config_sim(trace=False)
    prof = cProfile.Profile() if profile else None
    t0 = time.perf_counter()
    with redirect_stdout(quiet):
        if prof:
            prof.enable()
        t.run_sim()
        if prof:
            prof.disable()
    wall = time.perf_counter() - t0
    t.quit_sim()
    return np.asarray(stamps, dtype=np.int64), wall, prof


def tag(args):
    impl = "" if (not args.noise or args.noise_impl == "legacy") else "-" + args.noise_impl
    if args.noise and args.seed_mode != "manual":
        impl += "-" + args.seed_mode
    return f"{args.top}_{'noise' if args.noise else 'clean'}{impl}_{args.cycles}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--top", choices=TOPS, default="Pxtn")
    ap.add_argument("--cycles", type=int, default=2000, help="reference clock cycles")
    ap.add_argument("--noise", action="store_true", help="enable all noise sources (noiseEn_ALL=True)")
    ap.add_argument("--noise-impl", choices=["legacy", "buffered"], default="legacy",
                    help="noise generator; goldens use legacy (default) so they stay bit-exact")
    ap.add_argument("--seed-mode", choices=["manual", "derived"], default="manual",
                    help="noise seeds; goldens use the old hand-written seeds (manual, default)")
    ap.add_argument("--set", nargs="*", default=[], metavar="KEY=VAL", help="parameter overrides (python literals)")
    ap.add_argument("--profile", action="store_true", help="print cProfile top 25 (slows the run)")
    ap.add_argument("--save-golden", action="store_true", help="save result as golden reference")
    ap.add_argument("--check", action="store_true", help="compare bit-exactly against the golden reference")
    ap.add_argument("--note", default="", help="note written to bench/results.md")
    args = ap.parse_args()

    overrides = {}
    for kv in args.set:
        k, v = kv.split("=", 1)
        overrides[k] = eval(v, {}, {})
    name = tag(args) + "".join(f"_{k}-{v}" for k, v in overrides.items())

    stamps, wall, prof = build_and_run(args.top, args.cycles, args.noise, overrides, args.profile, args.noise_impl, args.seed_mode)
    n = len(stamps)
    print(f"[{name}] wall={wall:.2f}s  vco_edges={n}  us/vco_edge={1e6 * wall / max(n, 1):.1f}")

    os.makedirs(OUT_DIR, exist_ok=True)
    np.save(os.path.join(OUT_DIR, name + ".npy"), stamps)

    status = ""
    golden = os.path.join(GOLDEN_DIR, name + ".npy")
    if args.save_golden:
        os.makedirs(GOLDEN_DIR, exist_ok=True)
        np.save(golden, stamps)
        with open(golden[:-4] + ".json", "w") as f:
            json.dump({"top": args.top, "cycles": args.cycles, "noise": args.noise,
                       "overrides": overrides, "wall_s": wall, "vco_edges": n}, f, indent=2)
        status = "golden saved"
        print(f"golden saved -> {os.path.relpath(golden, ROOT)}")
    if args.check:
        ref = np.load(golden)
        if ref.shape == stamps.shape and np.array_equal(ref, stamps):
            status = "MATCH"
            print("CHECK: bit-exact MATCH with golden")
        else:
            m = min(len(ref), n)
            diff = np.nonzero(ref[:m] != stamps[:m])[0]
            first = int(diff[0]) if len(diff) else m
            status = f"MISMATCH (first diff at edge {first}, len {n} vs {len(ref)})"
            print("CHECK: " + status)
            if len(diff):
                print(f"  golden={ref[first]}  new={stamps[first]}  delta={int(stamps[first]) - int(ref[first])} as")

    with open(RESULTS_MD, "a") as f:
        if f.tell() == 0:
            f.write("| date | run | wall [s] | us/VCO edge | status | note |\n|---|---|---|---|---|---|\n")
        f.write(f"| {time.strftime('%Y-%m-%d %H:%M')} | {name} | {wall:.2f} | {1e6 * wall / max(n, 1):.1f} | {status} | {args.note} |\n")

    if prof:
        pstats.Stats(prof).sort_stats("tottime").print_stats(25)
    sys.exit(1 if status.startswith("MISMATCH") else 0)


if __name__ == "__main__":
    main()
