"""Example 2: basic fractional-N charge-pump PLL (MASH delta-sigma divider control, no MPFB).

    REF ──► PFD ──► CP ──► loop filter ──► VCO ──┬──► out
             ▲                                   │
             └──── ÷N[n] ◄───────────────────────┘
                     ▲
          N[n] = Nint + y[n]
                     ▲
             MASH-k ΔΣ (clocked by ÷N output, input alpha = frac(Divide_N))

The divide ratio toggles around Divide_N so that the average equals Divide_N exactly; the price is
the shaped quantization noise of the MASH (rising 20(k-1) dB/dec, filtered by the loop) and, for
MASH-1, fractional spurs. Compare with Example 3 (MPFB), which cancels most of that error.

Run:  python examples/fractional_pll.py [--cycles 8000] [--sdm 2] [--frac 0.0078125] [--noise]
"""
import argparse
import math

from pll_tb import Signal, block, instances, make_cfg, simulate, summary

from models.PFD_model_mpfb import PFD_model
from models.CP_model_mpfb import CP_model
from models.loop_filter_model import loop_filter_model_exact_dynamic
from models.vco_model import vco_model
from models.lo_divider import lo_divider_ideal
from models.SD_modulator import mash_modulator

from myhdl import always_comb, intbv

DEFAULTS = {"Divide_N": 50 + 2 ** -7, "multpfb_order": 1, "SDM_order": 2}


@block
def fractional_pll(cfg, i_ref, o_vco, i_mash_en):
    """i_mash_en: MASH clock enable. Until it goes high the PLL runs at N = floor(Divide_N)."""
    p = cfg.param
    up, dn = Signal(bool(0)), Signal(bool(0))
    i_cp = Signal(0.0)
    v_ctrl = Signal(0.0)
    vco_n = Signal(bool(0))
    div_p, div_n = Signal(bool(0)), Signal(bool(0))
    n_int = int(math.floor(p.Divide_N))
    n_div = Signal(n_int)
    mash_y = Signal(int(0))
    mash_valid = Signal(bool(0))
    alpha = Signal(intbv(p.frac_alpha)[p.frac_width:])          # frac(Divide_N) in fixed point

    pfd = PFD_model(cfg=cfg, noiseEN=p.noise_on("PFD"), ID=0, i_ref=i_ref, i_clk_feedback=div_p, o_up=up, o_dwn=dn)
    cp = CP_model(cfg=cfg, noiseEn=p.noise_on("CP"), ID=0, i_updt=o_vco, i_up=up, i_dwn=dn,
                  i_nomCurr=p.Icp, o_current=i_cp)
    flt = loop_filter_model_exact_dynamic(cfg=cfg, noiseEn=p.noise_on("FLT"), i_updt=o_vco,
                                          i_current_input=i_cp, o_voltage_output=v_ctrl)
    vco = vco_model(cfg=cfg, noiseEn=p.noise_on("VCO"), i_Vctrl=v_ctrl, o_lop=o_vco, o_lon=vco_n)
    div = lo_divider_ideal(cfg=cfg, i_div=n_div, noiseEn=False, i_LOP=o_vco, i_LON=vco_n,
                           o_LOP_PD=div_p, o_LON_PD=div_n)
    mash = mash_modulator(cfg=cfg, i_clk=div_p, i_rst=False, i_ce=i_mash_en, i_alpha=alpha,
                          o_valid=mash_valid, o_y=mash_y)

    @always_comb
    def ratio():
        n_div.next = n_int + mash_y

    return instances()


def run(cycles=8000, overrides=None, mash_enable_s=2.5e-6):
    ov = dict(DEFAULTS)
    ov.update(overrides or {})
    cfg = make_cfg(ov)
    stamps, _ = simulate(fractional_pll, cfg, cycles, mash_enable_s=mash_enable_s)
    return stamps, cfg


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cycles", type=int, default=8000)
    ap.add_argument("--sdm", type=int, default=2, choices=[1, 2, 3], help="MASH order")
    ap.add_argument("--frac", type=float, default=2 ** -7, help="fractional part of N")
    ap.add_argument("--noise", action="store_true", help="enable all noise sources")
    a = ap.parse_args()
    stamps, cfg = run(a.cycles, {"SDM_order": a.sdm, "Divide_N": 50 + a.frac, "noiseEn_ALL": a.noise})
    print(summary(stamps, cfg, skip_s=8e-6))
