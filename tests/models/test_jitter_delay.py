"""Self-contained test bench: jitter_delay_driver (models/jitter_delay_drvr.py).

A transport delay: every edge of w_in reaches o_out after prop_delay + jitter (clamped at >= 0).
Per-edge jitter (white part): σ = sqrt(10^(L0/10) · T_in) / 2π, T_in = 1/input_freq_Hz.
Known detail: the jitter applied to edge k is the one drawn at edge k-1 (kept for bit-exactness).
rst_clear (rising edge) cancels all edges still in flight.
"""
import math

import numpy as np
import pytest
from myhdl import Signal, StopSimulation, always, block, delay, instance, instances, now

from conftest import run_tb
from models.jitter_delay_drvr import jitter_delay_driver, jitter_delay_heap


@block
def clock(o_clk, period_as, n_cycles):
    @instance
    def gen():
        for _ in range(n_cycles):
            yield delay(period_as // 2)
            o_clk.next = 1
            yield delay(period_as - period_as // 2)
            o_clk.next = 0
        yield delay(10 * period_as)
        raise StopSimulation
    return gen


def run_delay(cfg, impl=jitter_delay_driver, noise=False, f_in=12.5e9, floor=-155.0, cross=0.0,
              prop=20e-12, n=20000, seed=11, clear_at_as=None):
    T = cfg.param.TIME_UNIT
    period = int(round(T / f_in))
    rec = {"in_r": [], "in_f": [], "out_r": [], "out_f": []}

    @block
    def tb():
        a, b = Signal(bool(0)), Signal(bool(0))
        clr = Signal(bool(0))
        c = clock(a, period, n)
        d = impl(cfg=cfg, w_in=a, o_out=b, noiseEn=noise, rst_clear=clr, prop_delay_s=prop,
                 input_freq_Hz=f_in, noise_floor_dBc=floor, cross_freq_Hz=cross, noise_seed=seed)

        @always(a.posedge)
        def r1():
            rec["in_r"].append(now())

        @always(a.negedge)
        def r2():
            rec["in_f"].append(now())

        @always(b.posedge)
        def r3():
            rec["out_r"].append(now())

        @always(b.negedge)
        def r4():
            rec["out_f"].append(now())

        if clear_at_as is not None:
            @instance
            def clear():
                yield delay(int(clear_at_as))
                clr.next = 1
        return instances()

    run_tb(tb)
    return {k: np.array(v, dtype=np.int64) for k, v in rec.items()}, T


def test_noiseless_delay_is_exact_on_both_edges(make_cfg):
    cfg = make_cfg()
    r, T = run_delay(cfg, n=500)
    assert np.all(r["out_r"] - r["in_r"] == int(20e-12 * T))
    assert np.all(r["out_f"] - r["in_f"] == int(20e-12 * T))


@pytest.mark.parametrize("f_in,floor", [(12.5e9, -155.0), (250e6, -170.0)])
def test_jitter_sigma_matches_formula(make_cfg, f_in, floor):
    cfg = make_cfg()
    r, T = run_delay(cfg, noise=True, f_in=f_in, floor=floor, prop=0.5 / f_in, n=20000)
    d = (r["out_r"][:len(r["in_r"])] - r["in_r"][:len(r["out_r"])]) / T
    sigma = math.sqrt(10 ** (floor / 10) / f_in) / (2 * math.pi)
    assert np.mean(d) == pytest.approx(0.5 / f_in, abs=0.05 * sigma)
    assert np.std(d) == pytest.approx(sigma, rel=0.05)


def test_jitter_is_white_edge_to_edge(make_cfg):
    cfg = make_cfg()
    r, T = run_delay(cfg, noise=True, n=20000)
    d = (r["out_r"][:len(r["in_r"])] - r["in_r"][:len(r["out_r"])]).astype(float)
    d -= d.mean()
    rho = np.corrcoef(d[:-1], d[1:])[0, 1]
    assert abs(rho) < 0.03


def test_same_seed_same_jitter_different_seed_different(make_cfg):
    cfg = make_cfg()
    r1, _ = run_delay(cfg, noise=True, n=2000, seed=5)
    r2, _ = run_delay(cfg, noise=True, n=2000, seed=5)
    r3, _ = run_delay(cfg, noise=True, n=2000, seed=6)
    assert np.array_equal(r1["out_r"], r2["out_r"])
    assert not np.array_equal(r1["out_r"], r3["out_r"])


def test_rst_clear_cancels_edges_in_flight(make_cfg):
    """With a delay longer than the clock period, several edges are in flight; a clear drops them."""
    cfg = make_cfg()
    T = cfg.param.TIME_UNIT
    period = int(round(T / 12.5e9))
    clear_at = 10 * period + period // 4                  # rising edge 10 is in flight (delay 3.3 periods)
    r, _ = run_delay(cfg, prop=3.3 / 12.5e9, n=40, clear_at_as=clear_at)
    n_in, n_out = len(r["in_r"]), len(r["out_r"])
    assert n_out < n_in                                    # some rising edges were cancelled
    assert np.all(np.diff(r["out_r"][r["out_r"] > clear_at]) == period)   # later edges unaffected


def test_fast_and_reference_implementation_agree(make_cfg):
    """jitter_delay_driver (transport, fast) == jitter_delay_heap (original heap + executor), noiseless."""
    cfg = make_cfg()
    a, _ = run_delay(cfg, n=300)
    b, _ = run_delay(cfg, impl=jitter_delay_heap, n=300)
    assert np.array_equal(a["out_r"], b["out_r"]) and np.array_equal(a["out_f"], b["out_f"])
