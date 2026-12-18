"""Self-contained test bench: loop filters (models/loop_filter_model.py, models/sampled_loop_filter_model.py).

Continuous filter `loop_filter_model_exact_dynamic` (Cz in series with Rz, parallel Cp):
    Z(s) = (1 + s τz) / (s C (1 + s τp)),   C = Cz + Cp,  τz = Rz Cz,  τp = Rz Cz Cp / C
Response to a current step I applied at t = 0:
    v(t) = I/C · [ t + (τz - τp)(1 - exp(-t/τp)) ]
Stimulus: constant update clock (VCO rate) + current step; output compared with v(t).
"""
import math

import numpy as np
import pytest
from myhdl import Signal, StopSimulation, always, block, delay, instance, instances, now

from conftest import run_tb
from models.loop_filter_model import loop_filter_model_exact_dynamic
from models.sampled_loop_filter_model import loop_filter_model_swtchd_dynmic

F_UPDT = 12.5e9


@block
def update_clock(o_clk, f_hz, t_unit):
    half = int(t_unit / f_hz) // 2

    @instance
    def gen():
        while True:
            yield delay(half)
            o_clk.next = not o_clk
    return gen


def step_response(cfg, i_step, t_step_s=10e-9, t_end_s=1.5e-6):
    T = cfg.param.TIME_UNIT
    out = []

    @block
    def tb():
        clk = Signal(bool(0))
        i_in = Signal(0.0)
        v = Signal(0.0)
        c = update_clock(clk, F_UPDT, T)
        dut = loop_filter_model_exact_dynamic(cfg=cfg, noiseEn=False, i_updt=clk, i_current_input=i_in,
                                              o_voltage_output=v)

        @instance
        def stim():
            yield delay(int(t_step_s * T))
            i_in.next = i_step
            yield delay(int((t_end_s - t_step_s) * T))
            raise StopSimulation

        @always(clk.posedge)
        def rec():
            out.append((now() / T, float(v)))
        return instances()

    run_tb(tb)
    a = np.array(out)
    return a[:, 0] - t_step_s, a[:, 1]


def analytic(cfg, i_step, t):
    p = cfg.param
    C = p.Cz + p.Cp
    tz = p.Rz * p.Cz
    tp = p.Rz * p.Cz * p.Cp / C
    t = np.maximum(t, 0)
    return i_step / C * (t + (tz - tp) * (1 - np.exp(-t / tp)))


def test_step_response_matches_analytic(make_cfg):
    cfg = make_cfg()
    i_step = 50e-6
    t, v = step_response(cfg, i_step)
    sel = t > 20e-9
    ref = analytic(cfg, i_step, t[sel])
    # the model updates once per clock edge (ZOH + operator splitting): allow 0.5 % or one step of slope
    assert np.max(np.abs(v[sel] - ref) / ref) < 5e-3


def test_no_input_no_change(make_cfg):
    cfg = make_cfg()
    t, v = step_response(cfg, 0.0, t_end_s=0.3e-6)
    assert np.all(v == 0.0)


def test_linearity(make_cfg):
    cfg = make_cfg()
    _, v1 = step_response(cfg, 10e-6, t_end_s=0.4e-6)
    _, v3 = step_response(cfg, 30e-6, t_end_s=0.4e-6)
    assert np.allclose(v3, 3 * v1, rtol=1e-9, atol=1e-15)


# ------------------------------------------------------------------------------------------------
def switched_run(cfg, q_extra, n_cycles=40, f_ref=250e6):
    """Sampled filter: i_switch is an inverted REF (as in the Pxtn top). A current pulse of charge q_extra
    is injected while the switch is open in cycle 5. Returns the output voltage at the end."""
    T = cfg.param.TIME_UNIT
    out = []
    period = int(T / f_ref)

    @block
    def tb():
        clk, sw = Signal(bool(0)), Signal(bool(0))
        i_in, v = Signal(0.0), Signal(0.0)
        c = update_clock(clk, F_UPDT, T)
        dut = loop_filter_model_swtchd_dynmic(cfg=cfg, noiseEn=False, i_updt=clk, i_switch=sw,
                                              i_current_input=i_in, o_voltage_output=v)

        @instance
        def stim():
            for n in range(n_cycles):
                sw.next = 0                                    # switch open: current goes into Cs
                if n == 5 and q_extra:
                    yield delay(period // 8)
                    i_in.next = q_extra / 100e-12
                    yield delay(int(100e-12 * T))
                    i_in.next = 0.0
                    yield delay(period // 2 - period // 8 - int(100e-12 * T))
                else:
                    yield delay(period // 2)
                sw.next = 1                                    # switch closed: Cs shares with Cp
                yield delay(period - period // 2)
            out.append(float(v))
            raise StopSimulation
        return instances()

    run_tb(tb)
    return out[-1]


def test_switched_filter_is_linear_in_injected_charge(make_cfg):
    """Equal steps of injected charge give equal steps of output voltage, with the right sign.
    All runs inject a packet, so they share the same event times (a run without the current edges
    would have a slightly different time-step pattern). Absolute levels include the per-cycle Voffset
    pre-charge of Cs, which cancels in the differences."""
    cfg = make_cfg()
    v1 = switched_run(cfg, 1e-15)
    v2 = switched_run(cfg, 2e-15)
    v3 = switched_run(cfg, 3e-15)
    assert v2 - v1 > 0
    assert (v3 - v2) == pytest.approx(v2 - v1, rel=1e-6)
