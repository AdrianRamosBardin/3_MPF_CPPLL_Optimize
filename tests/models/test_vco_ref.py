"""Self-contained test bench: VCO (models/vco_model.py) and reference clock (models/ref_clk.py), free-running.

VCO: f = VCO_center_freq + Kvco · Vctrl (linear mode). Noise: white period jitter (1/f² phase noise) +
pink period jitter (1/f³) + flat floor (jitter-delay cell). Intended profile:
    L(f) ≈ L_floor · (f_1f2 / f)² · (1 + f_1f3 / f)    for f << f_1f2
REF: with the default parameters only the two flat floors are active (REF_noise_floor in the jitter
delay, REF_BUFF_noise_floor in the buffer):  L = 10·log10(10^(L1/10) + 10^(L2/10)).
"""
import math

import numpy as np
import pytest
from myhdl import Signal, StopSimulation, always, block, instance, instances, now

from conftest import run_tb
from models.vco_model import vco_model
from models.ref_clk import ref_model


def vco_edges(cfg, v_ctrl, n_edges, noise=False):
    stamps = []

    @block
    def tb():
        v = Signal(float(v_ctrl))
        p_, n_ = Signal(bool(0)), Signal(bool(0))
        dut = vco_model(cfg=cfg, noiseEn=noise, i_Vctrl=v, o_lop=p_, o_lon=n_)

        @always(p_.posedge)
        def rec():
            stamps.append(now())
            if len(stamps) >= n_edges:
                raise StopSimulation
        return instances()

    run_tb(tb)
    return np.array(stamps, dtype=np.int64)


def ref_edges(cfg, n_edges, noise=False):
    stamps = []

    @block
    def tb():
        c = Signal(bool(0))
        dut = ref_model(cfg=cfg, noiseEn=noise, o_clk=c)

        @always(c.posedge)
        def rec():
            stamps.append(now())
            if len(stamps) >= n_edges:
                raise StopSimulation
        return instances()

    run_tb(tb)
    return np.array(stamps, dtype=np.int64)


def spectrum(stamps, nperseg):
    from scipy.signal import welch
    t = stamps.astype(float) * 1e-18
    k = np.arange(len(t), dtype=float)
    a, b = np.polyfit(k, t, 1)
    ph = 2 * np.pi * (t - (a * k + b)) / a
    f, s = welch(ph, fs=1 / a, window="hann", nperseg=nperseg, detrend="linear")
    return f, s / 2


def band(f, L, lo, hi):
    m = (f >= lo) & (f < hi)
    return 10 * np.log10(np.mean(L[m]))


@pytest.mark.parametrize("v", [-0.2, 0.0, 0.05, 0.3])
def test_vco_frequency_vs_control_voltage(make_cfg, v):
    cfg = make_cfg()
    p = cfg.param
    s = vco_edges(cfg, v, 20000)
    f = (len(s) - 101) / ((s[-1] - s[100]) * 1e-18)
    expected = p.VCO_center_freq + p.kVCO * v
    # periods are truncated to whole attoseconds: |error| <= 1 as per period
    assert f == pytest.approx(expected, rel=1.5e-8)


def test_vco_noiseless_edges_are_periodic(make_cfg):
    cfg = make_cfg()
    s = vco_edges(cfg, 0.0, 5000)
    d = np.diff(s[10:])
    assert d.max() - d.min() <= 1                              # integer-as rounding only


def test_vco_phase_noise_profile(make_cfg):
    cfg = make_cfg(noiseEn_ALL=True)
    p = cfg.param
    s = vco_edges(cfg, 0.0, 1 << 19, noise=True)
    f, L = spectrum(s, 1 << 16)
    for lo, hi in ((3e6, 6e6), (10e6, 20e6)):
        fc = math.sqrt(lo * hi)
        expected = p.VCO_noise_floor + 20 * math.log10(p.VCO_1F2_crossover / fc) \
            + 10 * math.log10(1 + p.VCO_1F3_crossover / fc)
        assert band(f, L, lo, hi) == pytest.approx(expected, abs=1.5), (lo, hi)


def test_ref_frequency(make_cfg):
    cfg = make_cfg()
    s = ref_edges(cfg, 2000)
    f = (len(s) - 11) / ((s[-1] - s[10]) * 1e-18)
    assert f == pytest.approx(cfg.param.REF_freq, rel=1e-9)


def test_ref_noise_floor(make_cfg):
    cfg = make_cfg(noiseEn_ALL=True)
    p = cfg.param
    s = ref_edges(cfg, 1 << 16, noise=True)
    f, L = spectrum(s, 1 << 12)
    expected = 10 * math.log10(10 ** (p.REF_noise_floor / 10) + 10 ** (p.REF_BUFF_noise_floor / 10))
    assert band(f, L, 2e6, 100e6) == pytest.approx(expected, abs=1.0)
