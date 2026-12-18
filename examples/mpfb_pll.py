"""Example 3: fractional-N PLL with multipath feedback (MPFB), i.e. the project's Pxtn top.

    REF ──► PFD_0 ─► CP_0 (Icp/2)     ─┐
       ├──► PFD_1 ─► CP_1 (Icp/4)     ─┤
       │    ...                         ├─► Σ I ──► sampled loop filter ──► VCO ──┬──► out
       └──► PFD_M-1 ─► CP_M-1 (Icp/2^(M-1)) ┘                                     │
             ▲  FB_0 .. FB_M-1                                                    │
             └── output FFs ◄── mux (pSel, xtend) ◄── retimer FFs ◄── ÷N[n] ◄─────┘
                                     ▲                                  ▲
                         MPFB accumulator (quantization error)      MASH ΔΣ

The MASH dithers N as in Example 2. The accumulator tracks the MASH quantization error and, each
reference cycle, delays the feedback edge of the selected paths (pSel bits) by 1, 2 or 4 VCO periods
(xtend). Path i carries the CP weight w_i = 2^-(i+1), so the extra charge is a binary-weighted DAC that
cancels the quantization error before it reaches the loop filter.

Integer mode (--integer): Divide_N = int(Divide_N) and the MASH is never enabled -> the accumulator
never runs, pSel = xtend = 0, every path uses the same edge. Used for the noise studies.

Run:  python examples/mpfb_pll.py [--cycles 8000] [--m 5] [--sdm 1] [--integer] [--noise]
"""
import argparse
import math

from pll_tb import block, make_cfg, simulate, summary

import mpfb_model_cppll_Pxtn as pxtn

DEFAULTS = {"Divide_N": 50 + 2 ** -7, "multpfb_order": 5, "SDM_order": 1}


@block
def mpfb_pll(cfg, i_ref, o_vco, i_mash_en):
    return pxtn.cppll_top(cfg=cfg, i_ref_clk=i_ref, o_vco_clk_p=o_vco, i_MASH_en=i_mash_en)


def run(cycles=8000, overrides=None, integer=False):
    ov = dict(DEFAULTS)
    ov.update(overrides or {})
    if integer:
        ov["Divide_N"] = float(math.floor(ov["Divide_N"]))
    cfg = make_cfg(ov)
    stamps, _ = simulate(mpfb_pll, cfg, cycles, mash_enable_s=None if integer else 2.5e-6)
    return stamps, cfg


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cycles", type=int, default=8000)
    ap.add_argument("--m", type=int, default=5, help="MPFB order (number of paths)")
    ap.add_argument("--sdm", type=int, default=1, choices=[1, 2, 3], help="MASH order")
    ap.add_argument("--integer", action="store_true", help="integer mode (MASH and accumulator off)")
    ap.add_argument("--noise", action="store_true", help="enable all noise sources")
    a = ap.parse_args()
    stamps, cfg = run(a.cycles, {"multpfb_order": a.m, "SDM_order": a.sdm, "noiseEn_ALL": a.noise}, a.integer)
    print(summary(stamps, cfg, skip_s=8e-6))
