"""Self-contained test benches: lo_divider_ideal (models/lo_divider.py) and mash_modulator (models/SD_modulator.py).

Divider: output period = N input periods; a new ratio on i_div is taken once per output period.
MASH-k (k = SDM_order): integer output y[n]; average(y) = alpha = frac_alpha / 2^frac_width;
output range MASH-1 {0,1}, MASH-2 {-1..2}, MASH-3 {-3..4}; quantization error (y - alpha) is shaped by
(1 - z^-1)^k, i.e. its PSD rises 20·k dB/decade at low frequency.
"""
import numpy as np
import pytest
from myhdl import Signal, StopSimulation, always, block, delay, instance, instances, intbv, now

from conftest import run_tb
from models.lo_divider import lo_divider_ideal
from models.SD_modulator import mash_modulator


@block
def clock(o_clk, period_as, n_cycles):
    @instance
    def gen():
        for _ in range(n_cycles):
            yield delay(period_as // 2)
            o_clk.next = 1
            yield delay(period_as - period_as // 2)
            o_clk.next = 0
        raise StopSimulation
    return gen


# ------------------------------------------------------------------------------------------------ divider
def divider_periods(cfg, N, n_in, change=None):
    T = cfg.param.TIME_UNIT
    period = int(round(T / 12.5e9))
    t_out = []

    @block
    def tb():
        a, an, o, on = Signal(bool(0)), Signal(bool(1)), Signal(bool(0)), Signal(bool(0))
        nd = Signal(int(N))
        c = clock(a, period, n_in)
        d = lo_divider_ideal(cfg=cfg, i_div=nd, noiseEn=False, i_LOP=a, i_LON=an, o_LOP_PD=o, o_LON_PD=on)

        @always(o.posedge)
        def rec():
            t_out.append(now())
            if change and len(t_out) == change[0]:
                nd.next = int(change[1])
        return instances()

    run_tb(tb)
    return np.diff(np.array(t_out)) / period


@pytest.mark.parametrize("N", [2, 7, 50, 51, 128])
def test_divider_ratio(make_cfg, N):
    cfg = make_cfg(Divide_N=float(N))
    per = divider_periods(cfg, N, 40 * N)
    assert np.all(per == N)


def test_divider_ratio_change_takes_effect_next_period(make_cfg):
    cfg = make_cfg(Divide_N=50.0)
    per = divider_periods(cfg, 50, 12000, change=(100, 53))
    assert set(per[:98]) == {50}
    assert set(per[101:]) == {53}
    assert set(per) == {50, 53}                           # no partial periods


# ------------------------------------------------------------------------------------------------ MASH
def mash_sequence(cfg, n_clk=1 << 15):
    p = cfg.param
    period = int(p.TIME_UNIT / 250e6)
    ys, valid = [], []

    @block
    def tb():
        clk = Signal(bool(0))
        y = Signal(int(0))
        v = Signal(bool(0))
        a = Signal(intbv(p.frac_alpha)[p.frac_width:])
        c = clock(clk, period, n_clk)
        m = mash_modulator(cfg=cfg, i_clk=clk, i_rst=False, i_ce=True, i_alpha=a, o_valid=v, o_y=y)

        @always(clk.negedge)
        def rec():
            ys.append(int(y))
            valid.append(bool(v))
        return instances()

    run_tb(tb)
    ys, valid = np.array(ys), np.array(valid)
    return ys[valid], p.frac_alpha / (1 << p.frac_width)


RANGES = {1: (0, 1), 2: (-1, 2), 3: (-3, 4)}


@pytest.mark.parametrize("order", [1, 2, 3])
@pytest.mark.parametrize("frac", [2 ** -7, 0.3141592, 0.75])
def test_mash_average_and_range(make_cfg, order, frac):
    cfg = make_cfg(SDM_order=order, Divide_N=50 + frac)
    y, alpha = mash_sequence(cfg)
    lo, hi = RANGES[order]
    assert y.min() >= lo and y.max() <= hi
    # running sum of the error stays bounded (that is what makes the average exact)
    err = np.cumsum(y - alpha)
    assert np.max(np.abs(err)) < 2 ** order
    assert abs(y.mean() - alpha) < 2 ** order / len(y)


def test_mash_noise_shaping_order(make_cfg):
    """Low-frequency slope of the quantization-error PSD grows by ~20 dB/dec per order."""
    from scipy.signal import welch
    slopes = {}
    for order in (1, 2, 3):
        cfg = make_cfg(SDM_order=order, Divide_N=50 + 0.3141592, dither_enable=False)
        y, alpha = mash_sequence(cfg, n_clk=1 << 16)
        f, s = welch(y - alpha, fs=1.0, nperseg=1 << 12)
        m = (f > 3e-3) & (f < 3e-2)
        slopes[order] = np.polyfit(np.log10(f[m]), 10 * np.log10(s[m] + 1e-30), 1)[0]
    assert slopes[2] > slopes[1] + 10
    assert slopes[3] > slopes[2] + 10
