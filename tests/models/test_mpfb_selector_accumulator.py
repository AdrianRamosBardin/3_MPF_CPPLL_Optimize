"""Self-contained test benches: MPFB path selector and accumulator.

multipath_feedback (models/multipath_selector.py, used by the Pxtn top)
    retimer chain: the divider edge re-sampled by the VCO, stage k is k VCO periods later
    path M-1     : always stage 0
    path i < M-1 : stage 0 if pSel bit (M-2-i) is 0, else stage 1 / 2 / 4 for xtend = 0 / 1 / 2
    -> a selected path's feedback edge is late by 1, 2 or 4 VCO periods (path 0 <-> pSel MSB)

multpfb_accumulator_fxp (models/accumulator_mpfb.py)
    tracks the MASH quantization error q (o_frac_Qnoise) and commands
        Q_cmd = factor(xtend) · pSel / 2^(M-1),  factor = 1, 2, 4
    so that |q - Q_cmd| <= factor · 2^-(M-1)   (one command LSB)
"""
import numpy as np
import pytest
from myhdl import Signal, StopSimulation, always, block, delay, instance, instances, intbv, now

from conftest import run_tb
from models.multipath_selector import multipath_feedback
from models.SD_modulator import mash_modulator
from models.accumulator_mpfb import multpfb_accumulator_fxp

T_VCO_AS = 80_000_000                 # 80 ps = 12.5 GHz (attoseconds)
DIV = 50                              # divider period in VCO periods


# ------------------------------------------------------------------------------------------------ selector
def path_delays(cfg, M, psel, xtend, n_vco=4000):
    """Feedback-edge delay of every path relative to path M-1, in VCO periods."""
    fb_t = [[] for _ in range(M)]
    prev = [False] * M

    @block
    def tb():
        vco, div = Signal(bool(0)), Signal(bool(0))
        fb = [Signal(bool(0)) for _ in range(M)]
        ps = Signal(intbv(psel)[M - 1:])
        xt = Signal(intbv(xtend)[2:])

        @instance
        def vco_clk():
            for _ in range(n_vco):
                yield delay(T_VCO_AS // 2)
                vco.next = 1
                yield delay(T_VCO_AS // 2)
                vco.next = 0
            raise StopSimulation

        @instance
        def div_clk():                        # ideal divider output, away from the VCO sampling edges
            yield delay(T_VCO_AS // 4)
            while True:
                div.next = 1
                yield delay(DIV // 2 * T_VCO_AS)
                div.next = 0
                yield delay(DIV // 2 * T_VCO_AS)

        dut = multipath_feedback(cfg=cfg, noiseEn=False, i_div=div, i_xtend=xt, i_clk_vco=vco, i_pSel=ps,
                                 o_clk_FB=fb)

        @always(*[f.posedge for f in fb])
        def rec():
            for i in range(M):
                if fb[i] and not prev[i]:
                    fb_t[i].append(now())
                prev[i] = bool(fb[i])

        @always(*[f.negedge for f in fb])
        def rec_n():
            for i in range(M):
                prev[i] = bool(fb[i])
        return instances()

    run_tb(tb)
    ref = np.array(fb_t[M - 1][3:30])
    out = []
    for i in range(M):
        e = np.array(fb_t[i])
        # nearest later-or-equal edge of path i for each edge of path M-1
        k = np.searchsorted(e, ref)
        out.append(np.unique((e[k] - ref) / T_VCO_AS))
    return out


@pytest.mark.parametrize("M,psel,xtend", [(5, 0b0000, 0), (5, 0b1000, 0), (5, 0b0101, 0), (5, 0b1111, 1),
                                          (5, 0b1001, 2), (8, 0b1010101, 0), (8, 0b0000001, 2)])
def test_selected_paths_are_delayed_by_1_2_4_vco_periods(make_cfg, M, psel, xtend):
    cfg = make_cfg(multpfb_order=M, SDM_order=3)              # SDM 3 -> 5 retimer stages (xtend up to 2)
    d = path_delays(cfg, M, psel, xtend)
    ext = {0: 1, 1: 2, 2: 4}[xtend]
    for i in range(M):
        selected = i < M - 1 and (psel >> (M - 2 - i)) & 1
        assert list(d[i]) == [ext if selected else 0], (i, d[i])


# ------------------------------------------------------------------------------------------------ accumulator
def accumulator_run(cfg, n=4000):
    p = cfg.param
    M = p.multpfb_order
    rec = []

    @block
    def tb():
        clk = Signal(bool(0))
        y, v = Signal(int(0)), Signal(bool(0))
        a = Signal(intbv(p.frac_alpha)[p.frac_width:])
        ps, xt, q = Signal(intbv(0)[M - 1:]), Signal(intbv(0)[2:]), Signal(0.0)

        @instance
        def ref_clk():
            for _ in range(n):
                yield delay(2_000_000_000)
                clk.next = 1
                yield delay(2_000_000_000)
                clk.next = 0
            raise StopSimulation

        m = mash_modulator(cfg=cfg, i_clk=clk, i_rst=False, i_ce=True, i_alpha=a, o_valid=v, o_y=y)
        acc = multpfb_accumulator_fxp(cfg=cfg, i_clk=clk, i_ce=v, i_rst=False, i_mash=y, i_alpha=a,
                                      o_sel_int=ps, o_xtend=xt, o_frac_Qnoise=q)

        @always(clk.negedge)
        def r():
            rec.append((int(ps), int(xt), float(q), bool(v)))
        return instances()

    run_tb(tb)
    r = np.array(rec)
    r = r[r[:, 3] == 1][20:]
    ps, xt, q = r[:, 0], r[:, 1].astype(int), r[:, 2]
    factor = np.choose(xt, [1, 2, 4, 4])
    return q, factor * ps / 2 ** (M - 1), factor, 2.0 ** -(M - 1)


@pytest.mark.parametrize("M", [4, 5, 8])
@pytest.mark.parametrize("frac", [2 ** -7, 0.3141592, 0.875])
def test_accumulator_tracks_quantization_error_mash1(make_cfg, M, frac):
    cfg = make_cfg(multpfb_order=M, SDM_order=1, Divide_N=50 + frac)
    q, cmd, factor, lsb = accumulator_run(cfg)
    assert np.all(factor == 1)                                  # MASH-1 never needs pulse extension
    assert np.all((q >= 0) & (q < 1))
    assert np.max(np.abs(q - cmd)) <= lsb + 1e-12


@pytest.mark.parametrize("frac", [2 ** -7, 0.3141592, 0.6])
def test_accumulator_mash2_tracks_when_target_is_non_negative(make_cfg, frac):
    """MASH-2: the target q spans about [-0.3, 1.7]. Where q >= 0 the command tracks within one
    command LSB (factor 2 when xtend = 1). Where q < 0 the command saturates at 0: a limitation of the
    pulse-extension scheme (extensions can only add charge), documented here."""
    cfg = make_cfg(multpfb_order=5, SDM_order=2, Divide_N=50 + frac)
    q, cmd, factor, lsb = accumulator_run(cfg)
    ok = q >= 0
    assert np.all(np.abs(q[ok] - cmd[ok]) <= factor[ok] * lsb + 1e-12)
    assert np.all(cmd[~ok] == 0)


@pytest.mark.xfail(strict=True, raises=ValueError,
                   reason="multpfb_accumulator_fxp: w_error_q range is too small for MASH-3 output +4 "
                          "(intbv value < minimum). Known issue, see docs/models.md (MPFB accumulator).")
def test_accumulator_accepts_full_mash3_range(make_cfg):
    cfg = make_cfg(multpfb_order=5, SDM_order=3, Divide_N=50 + 0.3141592)
    accumulator_run(cfg)
