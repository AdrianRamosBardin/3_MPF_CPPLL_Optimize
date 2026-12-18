"""Self-contained test bench: PFD_model (models/PFD_model_mpfb.py).

Stimulus: two ideal clocks (REF and feedback) with a fixed time offset Δ (feedback lags REF by Δ, or leads).
Model behaviour (tri-state PFD with delayed reset):
    UP  rises at t_ref + d_p          (d_p = PFD_prop_delay, jitter-delay cell)
    DWN rises at t_fb  + d_p
    reset (both low) at max(UP, DWN) + d_rst  -> both fall d_p later
so the pulse widths are  W_up = max(0, Δ) + d_rst + d_p ... and  W_up - W_dwn = Δ  (the PFD gain).
"""
import numpy as np
import pytest
from myhdl import Signal, StopSimulation, always, block, delay, instance, instances, now

from conftest import run_tb
from models.PFD_model_mpfb import PFD_model

F_REF = 250e6


@block
def clock(o_clk, period_as, offset_as, n_cycles):
    """Ideal square wave: first rising edge at offset_as, stops after n_cycles."""
    @instance
    def gen():
        yield delay(int(offset_as) + period_as // 2)
        for _ in range(n_cycles):
            o_clk.next = 1
            yield delay(period_as // 2)
            o_clk.next = 0
            yield delay(period_as - period_as // 2)
        raise StopSimulation
    return gen


def pulse_widths(cfg, delta_s, n_cycles=40, noise=False):
    """Run the PFD with the feedback edge delayed by delta_s (negative: feedback leads). Returns
    (UP widths, DWN widths, UP rise times relative to REF edges) in seconds."""
    T = cfg.param.TIME_UNIT
    period = int(round(T / F_REF))
    base = int(2e-9 * T)                     # 2 ns, keeps all edges positive
    rec = {"up_r": [], "up_f": [], "dn_r": [], "dn_f": [], "ref": []}

    @block
    def tb():
        ref, fb, up, dn = (Signal(bool(0)) for _ in range(4))
        c1 = clock(ref, period, base, n_cycles)
        c2 = clock(fb, period, base + int(delta_s * T), n_cycles + 1)
        dut = PFD_model(cfg=cfg, noiseEN=noise, ID=0, i_ref=ref, i_clk_feedback=fb, o_up=up, o_dwn=dn)

        @always(ref.posedge)
        def e():
            rec["ref"].append(now())

        @always(up.posedge)
        def a():
            rec["up_r"].append(now())

        @always(up.negedge)
        def b():
            rec["up_f"].append(now())

        @always(dn.posedge)
        def c():
            rec["dn_r"].append(now())

        @always(dn.negedge)
        def d():
            rec["dn_f"].append(now())
        return instances()

    run_tb(tb)
    n = min(len(v) for v in rec.values()) - 1
    r = {k: np.array(v[1:n + 1], dtype=float) / T for k, v in rec.items()}   # drop the first cycle
    return r["up_f"] - r["up_r"], r["dn_f"] - r["dn_r"], r


@pytest.mark.parametrize("delta_ps", [-150.0, -30.0, 0.0, 12.5, 200.0])
def test_width_difference_equals_phase_error(make_cfg, delta_ps):
    cfg = make_cfg()
    w_up, w_dn, _ = pulse_widths(cfg, delta_ps * 1e-12)
    assert np.allclose(w_up - w_dn, delta_ps * 1e-12, atol=2e-18)          # 1-2 as rounding


def test_reset_pulse_width(make_cfg):
    """Near lock (Δ = 1 ps) the lagging output pulses for the reset path delay d_rst + d_p."""
    cfg = make_cfg()
    p = cfg.param
    w_up, w_dn, _ = pulse_widths(cfg, 1e-12)
    expected = p.rstDelay + p.PFD_prop_delay
    assert np.allclose(w_dn, expected, atol=2e-18)
    assert np.allclose(w_up, expected + 1e-12, atol=2e-18)


def test_exactly_coincident_edges_reset_immediately(make_cfg):
    """Documents current behaviour: if REF and feedback edges coincide to the attosecond, the PFD takes
    the 'should not occur' branch and resets without d_rst -> both pulses last only d_p. Net charge is
    unaffected (equal widths). If you change this on purpose, update this test."""
    cfg = make_cfg()
    w_up, w_dn, _ = pulse_widths(cfg, 0.0)
    assert np.allclose(w_up - w_dn, 0.0)
    assert np.allclose(w_up, cfg.param.PFD_prop_delay, atol=2e-18)


def test_propagation_delay(make_cfg):
    cfg = make_cfg()
    _, _, r = pulse_widths(cfg, 50e-12)
    n = len(r["up_r"])
    assert np.allclose(r["up_r"] - r["ref"][:n], cfg.param.PFD_prop_delay, atol=2e-18)


def test_noise_adds_jitter_with_expected_sigma(make_cfg):
    """With noise, W_up - W_dwn - Δ = (u_f - u_r) - (d_f - d_r): 4 independent edge samples ->
    std = 2 σ_PFD, σ_PFD = sqrt(10^(L0/10) / f_ref) / 2π."""
    cfg = make_cfg(noiseEn_ALL=True)
    p = cfg.param
    w_up, w_dn, _ = pulse_widths(cfg, 30e-12, n_cycles=4000, noise=True)
    err = (w_up - w_dn) - 30e-12
    sigma = np.sqrt(10 ** (p.dBcpHzf0_PFD / 10) / p.REF_freq) / (2 * np.pi)
    assert abs(np.mean(err)) < 0.15 * sigma
    assert np.std(err) == pytest.approx(2 * sigma, rel=0.08)
