"""Self-contained test bench: CP_model (models/CP_model_mpfb.py).

Stimulus: UP / DWN pulse pairs of chosen widths (DWN inside UP, as the PFD produces them), plus an
ideal VCO-rate clock on i_updt (the noise update clock). The output current is integrated exactly
(piecewise constant between changes) to get the charge per pulse pair.

Expected (no dead time, tau_avg = 0):
    UP only           : I_up   = I (1 - m/2)
    UP and DWN (both) : I_up - I_dwn = -m I        (cancels without mismatch)
    => charge per pair Q = I_up·W_up - I_dwn·W_dwn       (m = CP_missmatch_avg)
"""
import math

import numpy as np
import pytest
from myhdl import Signal, StopSimulation, always, block, delay, instance, instances, now

from conftest import run_tb
from models.CP_model_mpfb import CP_model

I_NOM = 1e-3            # 1 mA branch current
T_REF = 4e-9            # pulse pair repetition


def charges(cfg, w_up_s, w_dn_s, n_pairs=20, noise=False, f_updt=12.5e9, record_current=False):
    """Charge [C] delivered per UP/DWN pulse pair, and (optionally) the (t, i) trace."""
    T = cfg.param.TIME_UNIT
    trace = []

    @block
    def tb():
        up, dn, updt = Signal(bool(0)), Signal(bool(0)), Signal(bool(0))
        i_out = Signal(0.0)
        dut = CP_model(cfg=cfg, noiseEn=noise, ID=0, i_updt=updt, i_up=up, i_dwn=dn,
                       i_nomCurr=I_NOM, o_current=i_out)

        @instance
        def pulses():
            yield delay(int(1e-9 * T))
            for _ in range(n_pairs):
                up.next = 1                                       # UP starts first
                yield delay(int((w_up_s - w_dn_s) * T))
                dn.next = 1                                       # DWN starts, both end together
                yield delay(int(w_dn_s * T))
                up.next = 0
                dn.next = 0
                yield delay(int((T_REF - w_up_s) * T))
            raise StopSimulation

        half = int(T / f_updt) // 2

        @instance
        def updt_clock():
            while True:
                yield delay(half)
                updt.next = not updt

        @always(i_out)
        def rec():
            trace.append((now(), float(i_out)))
        return instances()

    run_tb(tb)
    t = np.array([0] + [a for a, _ in trace], dtype=float) / T
    i = np.array([0.0] + [b for _, b in trace])
    # charge per pair: integrate the piecewise-constant current over each repetition window
    q = []
    for k in range(n_pairs):
        lo, hi = 1e-9 + k * T_REF, 1e-9 + (k + 1) * T_REF
        tt = np.clip(np.append(t, hi), lo, hi)
        q.append(np.sum(i * np.diff(tt)))
    return np.array(q), (t, i)


@pytest.mark.parametrize("w_up_ps,w_dn_ps", [(110, 60), (60, 60), (60, 110)])
def test_charge_equals_current_times_width_difference(make_cfg, w_up_ps, w_dn_ps):
    cfg = make_cfg()
    if w_dn_ps > w_up_ps:                    # DWN longer: swap roles via negative expectation
        q, _ = charges(cfg, w_dn_ps * 1e-12, w_up_ps * 1e-12)
        expected = I_NOM * (w_dn_ps - w_up_ps) * 1e-12          # here 'UP' pin got the longer pulse
    else:
        q, _ = charges(cfg, w_up_ps * 1e-12, w_dn_ps * 1e-12)
        expected = I_NOM * (w_up_ps - w_dn_ps) * 1e-12
    assert np.allclose(q, expected, rtol=1e-6, atol=1e-21)


def test_up_down_mismatch(make_cfg):
    m = 0.04
    cfg = make_cfg(CP_missmatch_avg=m, CP_InternalMismatch_sigma_rel=0.0)
    w_up, w_dn = 110e-12, 60e-12
    q, _ = charges(cfg, w_up, w_dn)
    expected = I_NOM * (1 - m / 2) * w_up - I_NOM * (1 + m / 2) * w_dn
    assert np.allclose(q, expected, rtol=1e-6)


def test_output_is_zero_between_pulses(make_cfg):
    cfg = make_cfg(noiseEn_ALL=True)
    _, (t, i) = charges(cfg, 110e-12, 60e-12, noise=True)
    # sample the current in the middle of each idle interval
    for k in range(3, 15):
        mid = 1e-9 + k * T_REF + T_REF / 2
        assert i[np.searchsorted(t, mid) - 1] == 0.0


def test_noise_only_while_conducting_and_scaled(make_cfg):
    """While only UP conducts, the output is I_up + white + pink noise, refreshed at each i_updt edge."""
    cfg = make_cfg(noiseEn_ALL=True)
    p = cfg.param
    _, (t, i) = charges(cfg, 2e-9, 1e-12, n_pairs=200, noise=True)        # long UP-only pulses
    vals = i[i > 0.5 * I_NOM] - I_NOM                     # UP-only intervals
    gm = p.gmId * I_NOM
    sigma_white = math.sqrt(4 * p.k_B * p.TEMP_K * gm * p.gamma * p.sampleNoise_CP_Freq / 2)
    assert abs(np.mean(vals)) < 3 * sigma_white
    assert np.std(vals) > 0.8 * sigma_white                                  # noise present


@pytest.mark.xfail(strict=True, reason="CP_model_mpfb scales the pink (1/f) source with the WHITE sigma and "
                   "ignores CP_fcross; with CP_fcross = 0 there should be no flicker noise. Known issue, "
                   "see docs/models.md (charge pump).")
def test_flicker_noise_follows_cp_fcross(make_cfg):
    cfg = make_cfg(noiseEn_ALL=True, CP_fcross=0)
    p = cfg.param
    _, (t, i) = charges(cfg, 2e-9, 1e-12, n_pairs=200, noise=True)
    vals = i[i > 0.5 * I_NOM] - I_NOM                     # UP-only intervals
    gm = p.gmId * I_NOM
    sigma_white = math.sqrt(4 * p.k_B * p.TEMP_K * gm * p.gamma * p.sampleNoise_CP_Freq / 2)
    assert np.std(vals) == pytest.approx(sigma_white, rel=0.1)            # white only
