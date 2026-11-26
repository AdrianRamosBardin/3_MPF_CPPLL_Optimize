"""Shared test bench + runner for the MPF-CPPLL top-level scripts.

    from common.helpers.run_top import run_top
    run_top(cppll_top, overrides={"noiseEn_ALL": True}, cycles=50_000, file_name="mpfb_cppll")

Builds REF clock -> cppll_top -> driver, runs the simulation and writes
  <file_name>.csv   VCO rising-edge timestamps [as], one per line (same format as before)
  <file_name>.json  run metadata: overrides, noise enables, seeds, cycles, wall time, git commit
  <file_name>.vcd   only with trace=True (slow: every signal change is written to disk)
"""
import json
import os
import subprocess
import sys
import time
from array import array

from myhdl import Signal, always, block, delay, instance, instances, now, traceSignals

try:
    from multipath_model_cppll.config.parameters import parameters
    from multipath_model_cppll.config.config import config
    from multipath_model_cppll.models.ref_clk import ref_model
    from multipath_model_cppll.common.helpers.driver import driver
except ImportError:
    from config.parameters import parameters
    from config.config import config
    from models.ref_clk import ref_model
    from common.helpers.driver import driver

NOISE_BLOCKS = ("REF", "VCO", "CP", "FLT", "PFD", "DIV", "MPFB")


def _git_commit():
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=here,
                             capture_output=True, text=True, timeout=5)
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=here,
                               capture_output=True, text=True, timeout=5).stdout.strip()
        return out.stdout.strip() + ("-dirty" if dirty else "") if out.returncode == 0 else None
    except Exception:
        return None


def build_cfg(overrides=None):
    return config(parameters(overrides=dict(overrides or {}) or None))


def run_top(cppll_top, overrides=None, cycles=50_000, file_name="mpfb_cppll", trace=False,
            cfg=None, mash_enable_s=2.5e-6, out_dir="."):
    """Run one simulation of `cppll_top`; returns (timestamps array('q'), metadata dict)."""
    overrides = dict(overrides or {})
    if cfg is None:
        cfg = build_cfg(overrides)
    param = cfg.param
    base = os.path.join(out_dir, file_name)

    stamps = array("q")
    record = stamps.append

    @block
    def model_int_cp_pll_top_tb():
        w_clk = Signal(bool(0))         # Reference OSC signal
        w_vco_p = Signal(bool(0))       # VCO positive output
        w_MASH_en = Signal(bool(0))

        @instance
        def stim():
            w_MASH_en.next = 0
            yield delay(int(mash_enable_s * param.TIME_UNIT))
            print(" MASH Modulator ON")
            w_MASH_en.next = 1

        inst_clk = ref_model(cfg=cfg, noiseEn=param.noise_on("REF"), o_clk=w_clk)
        inst_cppll_top = cppll_top(cfg=cfg, i_ref_clk=w_clk, o_vco_clk_p=w_vco_p, i_MASH_en=w_MASH_en)
        inst_driver = driver(i_clk=w_clk, i_SIMULATION_CYCLES=cycles)

        @always(w_vco_p.posedge)
        def record_vco_edge():
            record(now())

        return instances()

    if trace and os.path.exists(base + ".vcd"):
        os.remove(base + ".vcd")

    tb = model_int_cp_pll_top_tb()
    if trace:
        traceSignals.timescale = "1as"
        traceSignals.name = base
    tb.config_sim(trace=trace)

    noise_state = {b: param.noise_on(b) for b in NOISE_BLOCKS}
    print(f"[RUN] {file_name}: {cycles} ref cycles | noise: "
          + (", ".join(b for b, on in noise_state.items() if on) or "off")
          + f" | seeds: {param.seed_mode} (noise master {param.noise_seed_master},"
            f" mismatch master {param.mismatch_seed_master}) | noise_impl: {param.noise_impl}"
          + (" | VCD trace ON" if trace else ""))

    t0 = time.perf_counter()
    tb.run_sim()
    wall = time.perf_counter() - t0
    tb.quit_sim()
    print(f"Simulation time: {wall:.3f} seconds  ({len(stamps)} VCO edges, "
          f"{1e6 * wall / max(len(stamps), 1):.1f} us/edge)")

    # Outputs: timestamps CSV (same format as write_data_to_file_am) + metadata JSON
    with open(base + ".csv", "w") as f:
        if stamps:
            f.write("\n".join(map(str, stamps)))
            f.write("\n")

    meta = {
        "file": file_name + ".csv",
        "top": f"{cppll_top.__module__}.{getattr(cppll_top, '__name__', 'cppll_top')}",
        "cycles": cycles,
        "overrides": {k: (v if isinstance(v, (int, float, str, bool, type(None))) else repr(v))
                      for k, v in overrides.items()},
        "noise_enabled": noise_state,
        "noise_impl": param.noise_impl,
        "seed_mode": param.seed_mode,
        "noise_seed_master": param.noise_seed_master,
        "mismatch_seed_master": param.mismatch_seed_master,
        "noise_seed_offset": param.noise_seed_offset,
        "seeds": param.seed_table(),
        "REF_freq": param.REF_freq,
        "Divide_N": param.Divide_N,
        "multpfb_order": param.multpfb_order,
        "SDM_order": param.SDM_order,
        "vco_edges": len(stamps),
        "wall_s": round(wall, 3),
        "trace": trace,
        "git_commit": _git_commit(),
        "python": sys.version.split()[0],
        "date": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(base + ".json", "w") as f:
        json.dump(meta, f, indent=2)

    return stamps, meta
