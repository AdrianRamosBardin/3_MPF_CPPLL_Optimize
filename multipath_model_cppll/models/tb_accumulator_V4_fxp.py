"""
Cycle-by-cycle check of multpfb_accumulator_V4_fxp against multpfb_accumulator_V4.

Run from the multipath_model_cppll directory:
    python -m multipath_model_cppll.models.tb_accumulator_V4_fxp
"""
import random
from types import SimpleNamespace

from myhdl import Signal, intbv, block, always, delay, instance, StopSimulation, instances

from multipath_model_cppll.models.accumulator_mpfb import multpfb_accumulator_V4, multpfb_accumulator_V4_fxp
from multipath_model_cppll.models.SD_modulator import mash_modulator


def make_cfg(M, sdm, order, enable, frac_width=24, alpha=2**-9, dem_mode=0):
    # MASH111 reaches +4, which needs one bit more than parameters.py gives it
    mash_width = {1: 2, 2: 3, 3: 4}[sdm]
    return SimpleNamespace(param=SimpleNamespace(
        multpfb_order=M, SDM_order=sdm, frac_width=frac_width, mash_width=mash_width,
        requantizer_order=order, enRequantizer=enable, dem_mode=dem_mode,
        lfsr_width=16, lfsr_seed=1, enLFSR=True, acc_guard_bits=10, requant_guard_bits=4,
        dither_enable=False, ditherShapping=False, HK_a=0, dither_seed=0xFA14,
        frac_alpha=int(alpha * (1 << frac_width)),
    ))


@block
def compare_tb(cfg, cycles, seed, stats, desync=False):
    param = cfg.param
    S = param.multpfb_order - 1
    limit = 1 << (param.mash_width - 1)
    rng = random.Random(seed)

    clk = Signal(bool(0))
    rst = Signal(bool(1))
    ce = Signal(bool(0))
    mash_ce = Signal(bool(0))
    valid = Signal(bool(0))
    mash = Signal(intbv(0, min=-limit, max=limit))
    alpha = Signal(intbv(param.frac_alpha)[param.frac_width:])
    lut_sel = Signal(int(0))
    sel_float = [Signal(intbv(0)[2:]) for _ in range(S)]
    sel_fxp = [Signal(intbv(0)[2:]) for _ in range(S)]
    mon_float = Signal(float(0))
    mon_fxp = Signal(float(0))

    inst_mash = mash_modulator(cfg=cfg, i_clk=clk, i_rst=False if desync else rst, i_ce=mash_ce,
                               i_alpha=alpha, o_valid=valid, o_y=mash)
    inst_float = multpfb_accumulator_V4(cfg, clk, ce, rst, mash, alpha, lut_sel, sel_float, mon_float)
    inst_fxp = multpfb_accumulator_V4_fxp(cfg, clk, ce, rst, mash, alpha, lut_sel, sel_fxp, mon_fxp)

    @instance
    def clock():
        while True:
            yield delay(5)
            clk.next = not clk

    @instance
    def stimulus():
        for n in range(cycles):
            yield clk.negedge
            rst.next = n < 4 or rng.random() < 0.0005
            stall = rng.random() < 0.01
            # desync stalls the accumulator alone: it loses MASH samples, picks
            # up a DC offset and overloads the requantizer.
            mash_ce.next = n >= 2 and (desync or not stall)
            ce.next = n >= 4 and bool(valid) and not stall
            lut_sel.next = rng.randrange(0, 8)
        raise StopSimulation()

    @always(clk.negedge)
    def check():
        stats["cycles"] += 1
        stats["max_abs_q"] = max(stats["max_abs_q"], abs(float(mon_float)))
        if float(mon_float) != float(mon_fxp):
            stats["monitor_errors"] += 1
        if [int(s) for s in sel_float] != [int(s) for s in sel_fxp]:
            stats["sel_errors"] += 1
            if stats["first"] is None:
                stats["first"] = (stats["cycles"], float(mon_float),
                                  [int(s) for s in sel_float], [int(s) for s in sel_fxp])

    return instances()


def run(M, sdm, order, enable, cycles=40000, desync=False, **kw):
    stats = dict(cycles=0, sel_errors=0, monitor_errors=0, first=None, max_abs_q=0.0)
    tb = compare_tb(make_cfg(M, sdm, order, enable, **kw), cycles, 1234, stats, desync)
    tb.run_sim(quiet=1)
    return stats


if __name__ == "__main__":
    fails = 0
    for M in (4, 5, 6):
        for sdm in (1, 2, 3):
            for order, enable in ((0, False), (1, True), (2, True)):
                for alpha in (2**-9, 0.3137):
                    st = run(M, sdm, order, enable, alpha=alpha)
                    bad = st["sel_errors"] or st["monitor_errors"]
                    fails += bool(bad)
                    print(f"M={M} SDM={sdm} order={order} alpha={alpha:.5f}: "
                          f"cycles={st['cycles']} sel_errors={st['sel_errors']} "
                          f"monitor_errors={st['monitor_errors']} max|fracQ|={st['max_abs_q']:.2f} first={st['first']}")
    print("FAILED configurations:", fails)

    for sdm, order in ((2, 2), (3, 2)):
        st = run(4, sdm, order, True, desync=True, alpha=0.3137)
        print(f"overload SDM={sdm}: sel_errors={st['sel_errors']} max|fracQ|={st['max_abs_q']:.2f}")
