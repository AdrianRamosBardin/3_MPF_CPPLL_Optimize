"""Example 4: single blocks and small combinations, each driven by an ideal clock.

  noise_source()   white / uniform / pink generators: moments and PSD slope
  jitter_delay()   ideal clock -> jitter_delay_driver: mean delay and per-edge jitter vs the formula
  divider()        ideal VCO-rate clock -> lo_divider_ideal: output period = N input periods
  mash()           MASH-k alone: output alphabet, average = alpha, noise-shaping slope
  ref_vco_noise()  free-running REF / VCO models: phase-noise level vs the configured profile

Run:  python examples/blocks.py            (runs all demos and prints the numbers)
"""
import math

import numpy as np

from pll_tb import Signal, block, delay, instance, instances, always, now, make_cfg

from myhdl import intbv, StopSimulation
from common.helpers.noise import noise
from models.jitter_delay_drvr import jitter_delay_driver
from models.lo_divider import lo_divider_ideal
from models.SD_modulator import mash_modulator


@block
def ideal_clock(o_clk, period_as, n_edges=None):
    """Jitter-free square wave; stops the simulation after n_edges rising edges (if given)."""
    half1 = int(period_as) // 2
    half2 = int(period_as) - half1

    @instance
    def gen():
        n = 0
        while True:
            yield delay(half1)
            o_clk.next = 1
            n += 1
            yield delay(half2)
            o_clk.next = 0
            if n_edges is not None and n >= n_edges:
                raise StopSimulation
    return gen


def _run(tb):
    t = tb()
    t.config_sim(trace=False)
    t.run_sim()
    t.quit_sim()


# ------------------------------------------------------------------------------------------------
def noise_source(seed=1, n=1 << 18, impl=None):
    """Statistics of one noise source. Returns dict."""
    import os
    if impl:
        os.environ["PLLSIM_NOISE_IMPL"] = impl
    src = noise(seed, pinkNrows=32, replica=True)          # replica: not counted by the seed registry
    w = np.array([src.whiteNoiseGenerator() for _ in range(n)])
    u = np.array([src.uniformNoiseGenerator() for _ in range(n)])
    p = np.array([src.pinkNoiseGenerator() for _ in range(n)])
    from scipy.signal import welch
    f, s = welch(p, fs=1.0, nperseg=1 << 14)
    m = (f > 1e-3) & (f < 1e-1)
    slope = np.polyfit(np.log10(f[m]), 10 * np.log10(s[m]), 1)[0]
    fw, sw = welch(w, fs=1.0, nperseg=1 << 12)
    return {"white_mean": w.mean(), "white_var": w.var(), "uniform_min": u.min(), "uniform_max": u.max(),
            "pink_slope_dB_per_dec": slope, "white_psd_flatness_dB": 10 * np.log10(sw[5:].max() / sw[5:].min())}


# ------------------------------------------------------------------------------------------------
def jitter_delay(noise_en=True, f_in=12.5e9, floor_dBc=-155.0, prop_delay_s=20e-12, n_edges=20000, seed=7):
    """Ideal clock -> jitter_delay_driver. Returns measured and expected delay statistics [s]."""
    cfg = make_cfg({"noiseEn_ALL": noise_en})
    T = cfg.param.TIME_UNIT
    period_as = round(T / f_in)
    t_in, t_out = [], []

    @block
    def tb():
        a, b = Signal(bool(0)), Signal(bool(0))
        clk = ideal_clock(a, period_as, n_edges)
        dly = jitter_delay_driver(cfg=cfg, w_in=a, o_out=b, noiseEn=noise_en, rst_clear=False,
                                  prop_delay_s=prop_delay_s, input_freq_Hz=f_in, noise_floor_dBc=floor_dBc,
                                  cross_freq_Hz=0, noise_seed=seed)

        @always(a.posedge)
        def rin():
            t_in.append(now())

        @always(b.posedge)
        def rout():
            t_out.append(now())
        return instances()

    _run(tb)
    n = min(len(t_in), len(t_out))
    d = (np.array(t_out[:n]) - np.array(t_in[:n])) / T
    sigma_expected = math.sqrt(10 ** (floor_dBc / 10) / f_in) / (2 * math.pi) if noise_en else 0.0
    return {"mean_delay": d.mean(), "std_delay": d.std(), "sigma_expected": sigma_expected,
            "prop_delay": prop_delay_s, "edges": n}


# ------------------------------------------------------------------------------------------------
def divider(N=50, ratio_change=None, n_in=20000, f_in=12.5e9):
    """Ideal clock -> lo_divider_ideal. ratio_change = (after_n_output_edges, new_N). Returns output periods
    in units of input periods."""
    cfg = make_cfg({"Divide_N": float(N)})
    T = cfg.param.TIME_UNIT
    period_as = round(T / f_in)
    t_out = []

    @block
    def tb():
        a, an, o, on = Signal(bool(0)), Signal(bool(1)), Signal(bool(0)), Signal(bool(0))
        nd = Signal(int(N))
        clk = ideal_clock(a, period_as, n_in)
        div = lo_divider_ideal(cfg=cfg, i_div=nd, noiseEn=False, i_LOP=a, i_LON=an, o_LOP_PD=o, o_LON_PD=on)

        @always(o.posedge)
        def rec():
            t_out.append(now())
            if ratio_change and len(t_out) == ratio_change[0]:
                nd.next = int(ratio_change[1])
        return instances()

    _run(tb)
    return np.diff(np.array(t_out)) / period_as


# ------------------------------------------------------------------------------------------------
def mash(order=2, alpha=2 ** -7, n_clk=1 << 15, frac_width=24, f_clk=250e6):
    """MASH-k clocked by an ideal clock, enabled from the start. Returns output sequence (valid part)."""
    cfg = make_cfg({"SDM_order": order, "frac_width": frac_width, "Divide_N": 50 + alpha})
    p = cfg.param
    period_as = round(p.TIME_UNIT / f_clk)
    ys, valid = [], []

    @block
    def tb():
        clk = Signal(bool(0))
        y = Signal(int(0))
        v = Signal(bool(0))
        a = Signal(intbv(p.frac_alpha)[p.frac_width:])
        g = ideal_clock(clk, period_as, n_clk)
        m = mash_modulator(cfg=cfg, i_clk=clk, i_rst=False, i_ce=True, i_alpha=a, o_valid=v, o_y=y)

        @always(clk.negedge)
        def rec():
            ys.append(int(y))
            valid.append(bool(v))
        return instances()

    _run(tb)
    ys, valid = np.array(ys), np.array(valid)
    return ys[valid], p.frac_alpha / (1 << p.frac_width)


def mash_shaping_slope(y, alpha):
    """Slope [dB/dec] of the quantization-error PSD (y - alpha) between f/fs = 1e-3 and 1e-2."""
    from scipy.signal import welch
    f, s = welch(y - alpha, fs=1.0, nperseg=1 << 12)
    m = (f > 2e-3) & (f < 2e-2)
    return np.polyfit(np.log10(f[m]), 10 * np.log10(s[m] + 1e-30), 1)[0]


# ------------------------------------------------------------------------------------------------
if __name__ == "__main__":
    print("noise source (buffered):", {k: round(float(v), 4) for k, v in noise_source().items()})
    for en in (False, True):
        r = jitter_delay(noise_en=en)
        print(f"jitter_delay noise={en}: mean {r['mean_delay'] * 1e12:.4f} ps (prop {r['prop_delay'] * 1e12} ps), "
              f"std {r['std_delay'] * 1e15:.2f} fs (expected {r['sigma_expected'] * 1e15:.2f} fs)")
    per = divider(50, ratio_change=(100, 51), n_in=12000)
    print(f"divider: periods {sorted(set(np.round(per, 6)))} (50 then 51 input periods)")
    for k in (1, 2, 3):
        y, a = mash(k)
        print(f"MASH-{k}: alphabet {sorted(set(y.tolist()))}, mean {y.mean():.6f} (alpha {a:.6f}), "
              f"error PSD slope {mash_shaping_slope(y, a):.1f} dB/dec")
