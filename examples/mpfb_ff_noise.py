"""Example 5 (combined blocks): how the MPFB output flip-flop noise reaches the PLL output.

Condensed, in-process version of studies/mpfb_ff_pfd_noise (see docs/studies/mpfb_ff_noise.md for the
derivation). Integer-mode MPFB PLL (Example 3 with --integer); only the output FFs (or the PFDs) are
noisy. The noisy FFs are chosen by temporarily wrapping multipath_selector.out_jitter_FF, so no model
code is changed.

Theory: the loop sees e_eff = Σ w_i e_i with w_i = I_i / Icp (binary: 1/2, 1/4, ...), so
    independent FFs:   σ_eff² = Σw_i² σ_FF²  →  10·log10(1/3 + 2/3·4^-(M-1)) ≈ -4.7 dB vs one FF
    one FF (k) only:   share_k = w_k² / Σw_i²   (FF0 ≈ 75 %)

Run:  python examples/mpfb_ff_noise.py [--cycles 10000] [--m 5]
"""
import argparse
import contextlib
import math

import numpy as np

from pll_tb import block, make_cfg, simulate, phase_noise, integrated_jitter

import models.multipath_selector as ms
import mpfb_model_cppll_Pxtn as pxtn

ORIG_OUT_FF = ms.out_jitter_FF
ORIG_RETIM_FF = ms.retim_jitter_FF
ORIG_PFD = pxtn.PFD_model


@contextlib.contextmanager
def noisy_paths(out_ff=None, pfd=None, retimer=False):
    """Within the context: only output FFs in `out_ff` (None = all) are noisy, retimer FFs only if
    `retimer`, PFDs only those in `pfd` (None = all). Originals are restored on exit."""
    @block
    def out_jitter_FF(cfg, noiseEn, ID, i_D, i_clk, o_Q):
        return ORIG_OUT_FF(cfg, noiseEn and (out_ff is None or ID in out_ff), ID, i_D, i_clk, o_Q)

    @block
    def retim_jitter_FF(cfg, noiseEn, ID, i_D, i_clk, o_Q):
        return ORIG_RETIM_FF(cfg, noiseEn and retimer, ID, i_D, i_clk, o_Q)

    @block
    def PFD_model(cfg, noiseEN, i_ref, i_clk_feedback, o_up, o_dwn, ID):
        return ORIG_PFD(cfg=cfg, noiseEN=noiseEN and (pfd is None or ID in pfd), i_ref=i_ref,
                        i_clk_feedback=i_clk_feedback, o_up=o_up, o_dwn=o_dwn, ID=ID)

    ms.out_jitter_FF, ms.retim_jitter_FF, pxtn.PFD_model = out_jitter_FF, retim_jitter_FF, PFD_model
    try:
        yield
    finally:
        ms.out_jitter_FF, ms.retim_jitter_FF, pxtn.PFD_model = ORIG_OUT_FF, ORIG_RETIM_FF, ORIG_PFD


@block
def mpfb_top(cfg, i_ref, o_vco, i_mash_en):
    return pxtn.cppll_top(cfg=cfg, i_ref_clk=i_ref, o_vco_clk_p=o_vco, i_MASH_en=i_mash_en)


def only(block_name, **extra):
    """Overrides: noise on for one block only."""
    ov = {"noiseEn_ALL": True, "noiseEn_REF": False, "noiseEn_VCO": False, "noiseEn_CP": False,
          "noiseEn_FLT": False, "noiseEn_PFD": False, "noiseEn_DIV": False, "noiseEn_MPFB": False}
    ov["noiseEn_" + block_name] = True
    ov.update(extra)
    return ov


def run_case(M, cycles, block_name="MPFB", out_ff=None, pfd=None, correlated=False, seed=0):
    """Noise power of one integer-mode case, as 20*log10(RMS jitter 100 kHz-100 MHz / 1 s) [dB].

    All cases have the same spectral shape (the loop response), only the level changes, so jitter
    power ratios equal L(f) ratios. Integrating over ~2000 frequency bins gives a much steadier estimate
    than a narrow in-band average (which needs 20k+ cycles and several seeds to settle to ~0.2 dB)."""
    ov = only(block_name, multpfb_order=M, Divide_N=50.0, SDM_order=1, noise_seed_master=seed)
    if correlated:                         # every output FF gets the same seed -> one FF driving every path
        ov.update(seed_mode="manual", output_FF_Nseed=[777] * 16, noise_seed_offset=1000 * seed)
    cfg = make_cfg(ov)
    with noisy_paths(out_ff=out_ff, pfd=pfd):
        stamps, _ = simulate(mpfb_top, cfg, cycles, mash_enable_s=None)
    f, L, f0 = phase_noise(stamps, nperseg=1 << 16)
    return 20 * math.log10(integrated_jitter(f, L, f0, 1e5, 1e8))


def sum_w2(M):
    return 1 / 3 + (2 / 3) * 4.0 ** (-(M - 1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cycles", type=int, default=10000)
    ap.add_argument("--m", type=int, default=5)
    a = ap.parse_args()
    M = a.m
    L_ind = run_case(M, a.cycles)
    L_cor = run_case(M, a.cycles, correlated=True)
    L_ff0 = run_case(M, a.cycles, out_ff=[0])
    L_pfd = run_case(M, a.cycles, block_name="PFD")
    print(f"M = {M}, {a.cycles} ref cycles, RMS jitter 100 kHz - 100 MHz:")
    print(f"  all output FFs, independent : {1e15 * 10 ** (L_ind / 20):7.2f} fs")
    print(f"  all output FFs, one seed    : {1e15 * 10 ** (L_cor / 20):7.2f} fs")
    print(f"  independent - correlated    : {L_ind - L_cor:+8.2f} dB   (theory {10 * math.log10(sum_w2(M)):+.2f} dB)")
    print(f"  FF0 only: share {100 * 10 ** ((L_ff0 - L_ind) / 10):5.1f} %       (theory {100 * 0.25 / sum_w2(M):.1f} %)")
    print(f"  PFDs only - FFs only        : {L_pfd - L_ind:+8.2f} dB   (theory +8.0 dB)")
