"""Shared helpers for the example PLLs: configuration, test bench, phase-noise metrics.

Every example builds a myhdl block `top(cfg, i_ref, o_vco, i_mash_en)` and runs it with `simulate()`.
"""
import io
import os
import sys
from contextlib import redirect_stdout

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM_DIR = os.path.join(ROOT, "multipath_model_cppll")
if SIM_DIR not in sys.path:
    sys.path.insert(0, SIM_DIR)
os.environ.setdefault("JENKINS_HOME", "1")          # disables the tqdm progress bar of driver()

from myhdl import Signal, always, block, delay, instance, instances, now   # noqa: E402

with redirect_stdout(io.StringIO()):
    from config.parameters import parameters        # noqa: E402
    from config.config import config                # noqa: E402
    from models.ref_clk import ref_model            # noqa: E402
    from common.helpers.driver import driver        # noqa: E402

# Settings every example starts from. They are explicit so that the examples (and the tests built on
# them) do not depend on the defaults in parameters.py, which change while you experiment.
BASE = {
    "noiseEn_ALL": False,
    "noiseEn_REF": True, "noiseEn_VCO": True, "noiseEn_CP": True, "noiseEn_FLT": True,
    "noiseEn_PFD": True, "noiseEn_DIV": True, "noiseEn_MPFB": True,
    "CP_sigma_rel": 0.0, "retim_sigma_rel": 0.0, "output_FF_sigma_rel": 0.0,
    "CP_missmatch_avg": 0.0, "tau_avg": 0,
    "noise_impl": "buffered",
    "seed_mode": "derived",
    "noise_seed_master": 0,
    "mismatch_seed_master": 0,
}


def make_cfg(overrides=None, quiet=True):
    """config(parameters(BASE + overrides)). Parameter printouts are hidden when quiet."""
    ov = dict(BASE)
    ov.update(overrides or {})
    if quiet:
        with redirect_stdout(io.StringIO()):
            return config(parameters(overrides=ov))
    return config(parameters(overrides=ov))


def simulate(top, cfg, cycles, mash_enable_s=2.5e-6, quiet=True, probes=None):
    """Run REF -> top -> driver for `cycles` reference cycles.

    top:            block factory `top(cfg, i_ref, o_vco, i_mash_en)`
    mash_enable_s:  time at which i_mash_en goes high; None = never (integer mode)
    probes:         optional dict name -> @block factory probe(cfg, i_ref, o_vco, out_list) that appends
                    whatever it records to out_list (returned in extra[name])
    Returns (vco_rising_edge_times_as: np.int64 array, extra: dict of recorded lists).
    """
    param = cfg.param
    stamps = []
    extra = {}

    @block
    def tb():
        clk, vco, mash_en = Signal(bool(0)), Signal(bool(0)), Signal(bool(0))
        i_ref = ref_model(cfg=cfg, noiseEn=param.noise_on("REF"), o_clk=clk)
        i_top = top(cfg, clk, vco, mash_en)
        i_drv = driver(i_clk=clk, i_SIMULATION_CYCLES=cycles)
        probe_blocks = []
        for name, fn in (probes or {}).items():
            extra[name] = []
            probe_blocks.append(fn(cfg, clk, vco, extra[name]))

        if mash_enable_s is not None:
            @instance
            def stim():
                yield delay(int(mash_enable_s * param.TIME_UNIT))
                mash_en.next = 1

        @always(vco.posedge)
        def record():
            stamps.append(now())

        return instances()

    from common.helpers.seeds import reset_registry
    reset_registry()                    # new elaboration = new simulation (cfg objects may be reused)
    out = io.StringIO() if quiet else sys.stdout
    with redirect_stdout(out):
        t = tb()
        t.config_sim(trace=False)
        t.run_sim()
        t.quit_sim()
    return np.asarray(stamps, dtype=np.int64), extra


# ------------------------------------------------------------------------------------------------
# Metrics
def timing_error(stamps_as, skip_s=5e-6):
    """Linear-detrended edge timing error [s] and the fitted frequency f0 [Hz]."""
    t = np.asarray(stamps_as)
    t = t[t > skip_s * 1e18].astype(np.float64) * 1e-18
    k = np.arange(len(t), dtype=np.float64)
    a, b = np.polyfit(k, t, 1)
    return t - (a * k + b), 1.0 / a


def mean_frequency(stamps_as, skip_s=5e-6):
    """Average frequency from first and last edge after skip_s (exact for integer timestamps)."""
    t = np.asarray(stamps_as)
    t = t[t > skip_s * 1e18]
    return (len(t) - 1) / ((int(t[-1]) - int(t[0])) * 1e-18)


def phase_noise(stamps_as, skip_s=5e-6, nperseg=1 << 16):
    """f [Hz], single-sideband L(f) [dBc/Hz], f0 [Hz] (Welch, Hann window)."""
    from scipy.signal import welch
    err, f0 = timing_error(stamps_as, skip_s)
    ph = 2 * np.pi * f0 * err
    f, s = welch(ph, fs=f0, window="hann", nperseg=min(nperseg, len(ph)), detrend="linear")
    return f, 10 * np.log10(np.maximum(s / 2, 1e-300)), f0


def band_level(f, L, lo, hi):
    """Power-averaged L(f) over [lo, hi) [dBc/Hz]."""
    m = (f >= lo) & (f < hi)
    return float(10 * np.log10(np.mean(10 ** (L[m] / 10))))


def integrated_jitter(f, L, f0, lo, hi):
    """RMS jitter [s] integrated over [lo, hi)."""
    m = (f >= lo) & (f < hi)
    return float(np.sqrt(2 * np.sum(10 ** (L[m] / 10)) * (f[1] - f[0])) / (2 * np.pi * f0))


def summary(stamps, cfg, skip_s=5e-6):
    """Short text summary of a run (frequency, N, jitter, in-band level)."""
    p = cfg.param
    f, L, f0 = phase_noise(stamps, skip_s)
    fm = mean_frequency(stamps, skip_s)
    lines = [f"VCO edges          : {len(stamps)}",
             f"mean frequency     : {fm / 1e9:.9f} GHz  (N = {fm / p.REF_freq:.9f}, target {p.Divide_N:.9f})"]
    if len(stamps) > 4 * 4096:
        lines += [f"in-band L 0.2-1MHz : {band_level(f, L, 2e5, 1e6):.1f} dBc/Hz",
                  f"jitter 10k-100M    : {1e15 * integrated_jitter(f, L, f0, 1e4, 1e8):.1f} fs"]
    return "\n".join(lines)
