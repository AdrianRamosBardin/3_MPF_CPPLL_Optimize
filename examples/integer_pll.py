"""Example 1: classic integer-N charge-pump PLL.

    REF ──► PFD ──► CP ──► loop filter (Rz-Cz || Cp) ──► VCO ──┬──► out
             ▲                                               │
             └──────────────── ÷N (integer) ◄────────────────┘

Blocks (all from multipath_model_cppll/models):
  ref_model                         reference clock (1/f^2, 1/f^3 + floor noise)
  PFD_model (PFD_model_mpfb, ID 0)  tri-state PFD with delayed reset and jittered UP/DWN
  CP_model  (CP_model_mpfb, ID 0)   charge pump, full current Icp, thermal + flicker noise
  loop_filter_model_exact_dynamic   continuous type-II filter, exact RC updates
  vco_model                         VCO (Kvco, 1/f^2, 1/f^3 + floor noise)
  lo_divider_ideal                  integer divider, ratio read once per output period

Run:  python examples/integer_pll.py [--cycles 5000] [--noise] [--n 50]
"""
import argparse

from pll_tb import Signal, block, delay, instance, instances, make_cfg, simulate, summary

from models.PFD_model_mpfb import PFD_model
from models.CP_model_mpfb import CP_model
from models.loop_filter_model import loop_filter_model_exact_dynamic
from models.vco_model import vco_model
from models.lo_divider import lo_divider_ideal

# Integer mode: Divide_N must be an integer. multpfb_order = 1: one PFD/CP path carrying all of Icp.
DEFAULTS = {"Divide_N": 50.0, "multpfb_order": 1}


def make_integer_pll(n_step=None):
    """Return the PLL block factory. n_step = (time_s, new_N): change the divide ratio at time_s
    (frequency step, used to look at lock acquisition)."""

    @block
    def integer_pll(cfg, i_ref, o_vco, i_mash_en):
        return _integer_pll(cfg, i_ref, o_vco, n_step)
    return integer_pll


@block
def _integer_pll(cfg, i_ref, o_vco, n_step):
    p = cfg.param
    up, dn = Signal(bool(0)), Signal(bool(0))
    i_cp = Signal(0.0)
    v_ctrl = Signal(0.0)
    vco_n = Signal(bool(0))
    div_p, div_n = Signal(bool(0)), Signal(bool(0))
    n_div = Signal(int(p.Divide_N))

    pfd = PFD_model(cfg=cfg, noiseEN=p.noise_on("PFD"), ID=0, i_ref=i_ref, i_clk_feedback=div_p, o_up=up, o_dwn=dn)
    cp = CP_model(cfg=cfg, noiseEn=p.noise_on("CP"), ID=0, i_updt=o_vco, i_up=up, i_dwn=dn,
                  i_nomCurr=p.Icp, o_current=i_cp)
    flt = loop_filter_model_exact_dynamic(cfg=cfg, noiseEn=p.noise_on("FLT"), i_updt=o_vco,
                                          i_current_input=i_cp, o_voltage_output=v_ctrl)
    vco = vco_model(cfg=cfg, noiseEn=p.noise_on("VCO"), i_Vctrl=v_ctrl, o_lop=o_vco, o_lon=vco_n)
    div = lo_divider_ideal(cfg=cfg, i_div=n_div, noiseEn=False, i_LOP=o_vco, i_LON=vco_n,
                           o_LOP_PD=div_p, o_LON_PD=div_n)

    if n_step is not None:
        t_step, n_new = n_step

        @instance
        def ratio_step():
            yield delay(int(t_step * p.TIME_UNIT))
            n_div.next = int(n_new)

    return instances()


integer_pll = make_integer_pll()


def run(cycles=5000, overrides=None, n_step=None):
    ov = dict(DEFAULTS)
    ov.update(overrides or {})
    cfg = make_cfg(ov)
    stamps, _ = simulate(make_integer_pll(n_step), cfg, cycles, mash_enable_s=None)
    return stamps, cfg


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cycles", type=int, default=5000)
    ap.add_argument("--noise", action="store_true", help="enable all noise sources")
    ap.add_argument("--n", type=float, default=50.0, help="integer divide ratio")
    ap.add_argument("--step", type=int, default=None, metavar="N2", help="switch to ratio N2 at 4 us")
    a = ap.parse_args()
    step = (4e-6, a.step) if a.step else None
    stamps, cfg = run(a.cycles, {"noiseEn_ALL": a.noise, "Divide_N": float(int(a.n))}, n_step=step)
    print(summary(stamps, cfg, skip_s=15e-6 if step else 5e-6))
    if step:
        import numpy as np
        t = stamps.astype(float) * 1e-18
        fi = 1 / np.diff(t)                                  # instantaneous VCO frequency
        for tq in (3e-6, 5e-6, 8e-6, 12e-6, 16e-6):
            k = np.searchsorted(t, tq)
            print(f"  t = {tq * 1e6:5.1f} us   f_vco = {np.mean(fi[k:k + 500]) / 1e9:.6f} GHz")
