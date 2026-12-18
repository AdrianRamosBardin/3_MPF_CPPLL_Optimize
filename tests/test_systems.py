"""Full-PLL tests built on the examples (examples/*.py) and the project tops.

Two kinds of checks:
  * physics: lock, exact average divide ratio, MPFB cancellation, integer mode = no quantization noise
  * golden : bit-exact VCO edge times against tests/golden/*.npy and bench/golden/*.npy, so that ANY
             change in behaviour is noticed. After an intended change: pytest --regen-golden
             (and bench/bench_sim.py --save-golden for the bench references), then commit the new files.
"""
import os
import random

import numpy as np
import pytest

import pll_tb
from pll_tb import Signal, always, block, instances, now, make_cfg, simulate
import integer_pll
import fractional_pll
import mpfb_pll

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@block
def ref_probe(cfg, clk, vco, out):
    """Probe for simulate(): records the reference rising edges into `out`."""
    @always(clk.posedge)
    def r():
        out.append(now())
    return r


def count_vco_edges_between(vco, ref, i0, K):
    """Number of VCO rising edges between reference edges i0 and i0+K."""
    vco = np.asarray(vco)
    return int(np.searchsorted(vco, ref[i0 + K]) - np.searchsorted(vco, ref[i0]))


# ------------------------------------------------------------------------------------------------ integer
@pytest.mark.parametrize("N", [37, 50])
def test_integer_pll_locks_exactly(N):
    stamps, cfg = integer_pll.run(2500, {"Divide_N": float(N)})
    f = pll_tb.mean_frequency(stamps)
    assert f / cfg.param.REF_freq == pytest.approx(N, abs=1e-9)
    err, _ = pll_tb.timing_error(stamps)
    # noiseless: only the VCO's 1-as period truncation is left (a few tens of as of wander)
    assert np.max(np.abs(err)) < 1e-16


def test_integer_pll_relocks_after_ratio_step():
    stamps, cfg = integer_pll.run(5000, n_step=(4e-6, 51))
    t = stamps.astype(float) * 1e-18
    fi = 1 / np.diff(t)
    k = np.searchsorted(t, 8e-6)                                 # 4 us after the step (BW ~3.7 MHz)
    assert np.mean(fi[k:k + 2000]) == pytest.approx(51 * cfg.param.REF_freq, rel=1e-6)


def test_integer_pll_noise_reproducible_and_seeded():
    a, _ = integer_pll.run(800, {"noiseEn_ALL": True, "noise_seed_master": 3})
    b, _ = integer_pll.run(800, {"noiseEn_ALL": True, "noise_seed_master": 3})
    c, _ = integer_pll.run(800, {"noiseEn_ALL": True, "noise_seed_master": 4})
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_integer_pll_golden(golden):
    stamps, _ = integer_pll.run(1500, {"noiseEn_ALL": True, "noise_seed_master": 1})
    golden("integer_pll_noise_1500", stamps)


# ------------------------------------------------------------------------------------------------ fractional
@pytest.mark.parametrize("sdm", [1, 2, 3])
def test_fractional_pll_average_ratio_is_exact(sdm):
    frac = 2 ** -7
    cfg = make_cfg({**fractional_pll.DEFAULTS, "SDM_order": sdm, "Divide_N": 50 + frac})
    stamps, extra = simulate(fractional_pll.fractional_pll, cfg, 6000, probes={"ref": ref_probe})
    ref = np.array(extra["ref"])
    K = 4096                                                     # 32 periods of the 1/128 pattern
    n = count_vco_edges_between(stamps, ref, 1500, K)
    assert abs(n - K * (50 + frac)) <= 2 ** sdm                  # bounded accumulated quantization error


def test_fractional_pll_golden(golden):
    stamps, _ = fractional_pll.run(1500, {"SDM_order": 2})
    golden("fractional_pll_mash2_1500", stamps)


# ------------------------------------------------------------------------------------------------ MPFB
def test_mpfb_integer_mode_has_no_quantization_noise():
    stamps, cfg = mpfb_pll.run(2000, integer=True)
    assert pll_tb.mean_frequency(stamps) / cfg.param.REF_freq == pytest.approx(50.0, abs=1e-9)
    f, L, _ = pll_tb.phase_noise(stamps)
    assert pll_tb.band_level(f, L, 2e5, 1e7) < -250


def test_mpfb_cancels_mash1_quantization_noise():
    """Same fractional ratio, MASH-1: the plain fractional-N PLL has a large fractional spur; the MPFB
    (M = 5) removes most of it."""
    plain, _ = fractional_pll.run(6000, {"SDM_order": 1})
    mpfb, _ = mpfb_pll.run(6000, {"SDM_order": 1, "multpfb_order": 5})
    j = {}
    for name, s in (("plain", plain), ("mpfb", mpfb)):
        f, L, f0 = pll_tb.phase_noise(s, skip_s=8e-6)
        j[name] = pll_tb.integrated_jitter(f, L, f0, 1e5, 1e8)
    assert j["plain"] > 1e-12                                    # > 1 ps
    assert j["mpfb"] < 0.01 * j["plain"]                         # > 40 dB better


# ------------------------------------------------------------------------------------------------ bench goldens
# Settings of the original bench references (bench/golden/*.npy, made on the unoptimized code):
# legacy noise generator, hand-written seeds, 1.5 % FF delay mismatch, all blocks noisy when noise is on.
BENCH = {"noise_impl": "legacy", "seed_mode": "manual", "retim_sigma_rel": 0.015, "output_FF_sigma_rel": 0.015,
         "Divide_N": 50 + 2 ** -7, "SDM_order": 1, "multpfb_order": 5}
TOPS = {"Pxtn": "mpfb_model_cppll_Pxtn", "sPxtn": "mpfb_model_cppll_sweep_sPxtn"}


@pytest.mark.parametrize("top", ["Pxtn", "sPxtn"])
@pytest.mark.parametrize("noisy", [False, True], ids=["clean", "noise"])
def test_bench_golden_bit_exact(top, noisy):
    path = os.path.join(ROOT, "bench", "golden", f"{top}_{'noise' if noisy else 'clean'}_2000.npy")
    mod = __import__(TOPS[top])

    @block
    def dut(cfg, i_ref, o_vco, i_mash_en):
        return mod.cppll_top(cfg=cfg, i_ref_clk=i_ref, o_vco_clk_p=o_vco, i_MASH_en=i_mash_en)

    cfg = make_cfg({**BENCH, "noiseEn_ALL": noisy})
    random.seed(0)                                               # the sPxtn top draws from `random`
    stamps, _ = simulate(dut, cfg, 2000)
    ref = np.load(path)
    assert stamps.shape == ref.shape and np.array_equal(stamps, ref), \
        "differs from bench golden: if intended, regenerate with bench/bench_sim.py --save-golden"
