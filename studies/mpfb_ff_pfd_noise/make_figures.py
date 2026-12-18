"""Theory vs simulation figures for the MPFB output-FF / PFD noise write-up (reads out/results.json + out/*.npy)."""
import glob
import io
import json
import os
import sys
from contextlib import redirect_stdout

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.signal import welch

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
sys.path.insert(0, os.path.join(HERE, "..", "..", "multipath_model_cppll"))
with redirect_stdout(io.StringIO()):
    from config.parameters import parameters
    P = parameters(overrides={"multpfb_order": 5, "Divide_N": 50.0})

R = {r["name"]: r for r in json.load(open(os.path.join(OUT, "results.json"))) if not r.get("error")}
plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": 0.3, "figure.dpi": 130,
                     "axes.spines.top": False, "axes.spines.right": False})
C_FF, C_PFD, C_TH, C_EQ = "#1f5fa8", "#b5532a", "#222222", "#6a8f3a"

# ---------------- loop parameters & theory ----------------
fref, N = P.REF_freq, P.Divide_N
fvco = fref * N
Icp, Kv, Rz, Cz, Cp = P.Icp, P.kVCO, P.Rz, P.Cz, P.Cp
sig_ff = np.sqrt(10 ** (P.output_FF_noise_floor / 10) * (1 / fvco)) / (2 * np.pi)     # per edge [s]
sig_pfd = np.sqrt(10 ** (P.dBcpHzf0_PFD / 10) * (1 / fref)) / (2 * np.pi)             # per delay cell edge [s]


def sumw2(M):
    return 1 / 3 + (2 / 3) * 4.0 ** (-(M - 1))


def weights(M):
    return np.array([2.0 ** -(i + 1) for i in range(M - 1)] + [2.0 ** -(M - 1)])


def T2(f):
    """|G/(1+G)|^2, continuous-time 3rd-order CP-PLL (Rz, Cz, Cp; sampled Cs/switch ignored)."""
    s = 2j * np.pi * f
    Z = (1 + s * Rz * Cz) / (s * (Cz + Cp) * (1 + s * Rz * Cz * Cp / (Cz + Cp)))
    G = Icp * Kv * Z / (N * s)
    return np.abs(G / (1 + G)) ** 2


def L_flat(sig2):
    """In-band (|T|=1) SSB phase noise at the VCO for white feedback timing jitter of variance sig2 per ref edge."""
    return 10 * np.log10((2 * np.pi * fvco) ** 2 * sig2 / fref)


def band_avg_T2(lo, hi):
    f = np.linspace(lo, hi, 2000)
    return 10 * np.log10(np.mean(T2(f)))


def spectrum(names, nper=1 << 18):
    """seed-averaged spectrum from the saved timestamps."""
    acc = None
    for n in names:
        t = np.load(os.path.join(OUT, n + ".npy"))
        t = t[t > 5e-6 * 1e18].astype(float) * 1e-18
        k = np.arange(len(t), dtype=float)
        a, b = np.polyfit(k, t, 1)
        ph = 2 * np.pi * (t - (a * k + b)) / a
        f, s = welch(ph, fs=1 / a, window="hann", nperseg=nper, detrend="linear")
        acc = s / 2 if acc is None else acc + s / 2
    return f, 10 * np.log10(acc / len(names))


def lvl(prefix, M, seeds=(0, 1, 2), key="L_inband_dB"):
    v = [10 ** (R[f"{prefix}_M{M}_s{s}"][key] / 10) for s in seeds if f"{prefix}_M{M}_s{s}" in R]
    return 10 * np.log10(np.mean(v))


numbers = {}
numbers["sigma_ff_fs"] = sig_ff * 1e15
numbers["sigma_pfd_fs"] = sig_pfd * 1e15
numbers["T2_band_dB"] = band_avg_T2(2e5, 1e6)
numbers["L_flat_single_ff"] = L_flat(sig_ff ** 2)
numbers["L_flat_ff_M5"] = L_flat(sumw2(5) * sig_ff ** 2)
numbers["L_flat_pfd_M5"] = L_flat(sumw2(5) * 4 * sig_pfd ** 2)
for k in ("Icp", "Rz", "Cz", "Cp", "Cs"):
    numbers[k] = getattr(P, k)
# closed loop -3 dB and peaking
fgrid = np.logspace(4, 9, 4000)
t2 = 10 * np.log10(T2(fgrid))
numbers["peak_dB"] = float(t2.max())
numbers["f_peak_MHz"] = float(fgrid[t2.argmax()] / 1e6)
numbers["f_3dB_MHz"] = float(fgrid[np.argmax(t2 < -3)] / 1e6)
numbers["fz_kHz"] = 1 / (2 * np.pi * Rz * Cz) / 1e3
numbers["fp_MHz"] = 1 / (2 * np.pi * Rz * Cz * Cp / (Cz + Cp)) / 1e6

# finer low-frequency check (one long segment per seed, averaged over 50-150 kHz)
f_lo, L_lo = spectrum([f"ff_corr_M5_s{s}" for s in range(3)], nper=1 << 19)
m = (f_lo > 5e4) & (f_lo < 1.5e5)
numbers["ff_corr_M5_50_150k"] = float(10 * np.log10(np.mean(10 ** (L_lo[m] / 10))))
numbers["ff_corr_M5_50_150k_theory"] = float(L_flat(sig_ff ** 2) + 10 * np.log10(np.mean(T2(f_lo[m]))))
f_lo, L_lo = spectrum([f"ff_all_M5_s{s}" for s in range(3)], nper=1 << 19)
numbers["ff_all_M5_50_150k"] = float(10 * np.log10(np.mean(10 ** (L_lo[m] / 10))))
numbers["ff_all_M5_50_150k_theory"] = float(L_flat(sumw2(5) * sig_ff ** 2) + 10 * np.log10(np.mean(T2(f_lo[m]))))

# ---------------- Fig 1: FF spectra vs theory ----------------
fig, ax = plt.subplots(figsize=(8, 4.6))
for names, lab, col, s2 in (([f"ff_corr_M5_s{s}" for s in range(3)], "all FFs share one seed (≡ one FF)", "#888888", sig_ff ** 2),
                            ([f"ff_all_M5_s{s}" for s in range(3)], "independent seeds, M = 5", C_FF, sumw2(5) * sig_ff ** 2)):
    f, L = spectrum(names)
    sel = (f > 1e5) & (f < 1.2e8)
    ax.semilogx(f[sel], L[sel], color=col, lw=1, label=f"simulation: {lab}")
    ax.semilogx(fgrid, L_flat(s2) + 10 * np.log10(T2(fgrid)), "--", color=col if col != C_FF else C_TH, lw=1.4,
                label=f"theory: {lab}")
ax.set(xlim=(1e5, 1.2e8), ylim=(-200, -130), xlabel="Offset frequency [Hz]", ylabel="L(f) [dBc/Hz]",
       title="Output-FF noise at the PLL output (integer mode, 3 seeds averaged)")
ax.legend(fontsize=8, loc="lower left")
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig1_ff_spectra.png"))

# ---------------- Fig 2: level vs M ----------------
Ms = np.arange(4, 11)
fig, axs = plt.subplots(1, 2, figsize=(10, 4.2))
ax = axs[0]
ff = np.array([lvl("ff_all", M) for M in Ms])
pf = np.array([lvl("pfd_all", M) for M in Ms])
th = 10 * np.log10([sumw2(M) for M in Ms])
ax.plot(Ms, ff - ff[0], "o-", color=C_FF, label="output FFs: simulation")
ax.plot(Ms, pf - pf[0], "s-", color=C_PFD, label="PFDs: simulation")
ax.plot(Ms, th - th[0], "k--", label=r"theory $10\log_{10}(\Sigma w_i^2)$")
ax.set(xlabel="MPFB order M", ylabel="change vs M = 4 [dB]", title="In-band level vs M (zoomed)", ylim=(-0.3, 0.1))
ax.legend(fontsize=8)
ax = axs[1]
Mx = np.arange(1, 11)
ax.plot(Mx, 10 * np.log10([sumw2(M) if M > 1 else 1 for M in Mx]), "o-", color=C_FF, label="binary-weighted CP (this design)")
ax.plot(Mx, -10 * np.log10(Mx), "o--", color=C_EQ, label="equal weights $w_i = 1/M$ (lower bound)")
ax.axhline(10 * np.log10(1 / 3), color="#999999", lw=0.8)
ax.text(10, 10 * np.log10(1 / 3) - 0.55, "−4.77 dB (Σw² → 1/3)", ha="right", fontsize=8, color="#555555")
corr5 = lvl("ff_corr", 5)
ax.plot([5, 8], [lvl("ff_all", 5) - corr5, lvl("ff_all", 8) - lvl("ff_corr", 8)], "D", color="k", ms=6,
        label="simulation: independent − correlated")
ax.set(xlabel="MPFB order M", ylabel="noise power vs one FF [dB]", title="Averaging gain of M independent FFs")
ax.legend(fontsize=8)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig2_level_vs_M.png"))

# ---------------- Fig 3: per-FF contributions ----------------
fig, axs = plt.subplots(1, 2, figsize=(10, 4.2))
ax = axs[0]
ks = np.arange(5)
Pk = np.array([np.mean([10 ** (R[f"ff_single_M5_k{k}_s{s}"]["L_inband_dB"] / 10) for s in (0, 1)]) for k in ks])
Pp = np.array([np.mean([10 ** (R[f"pfd_single_M5_k{k}_s{s}"]["L_inband_dB"] / 10) for s in (0, 1)]) for k in ks])
w = weights(5)
x = np.arange(5)
ax.bar(x - 0.27, 100 * Pk / Pk.sum(), 0.27, color=C_FF, label="output FF k only (sim)")
ax.bar(x, 100 * Pp / Pp.sum(), 0.27, color=C_PFD, label="PFD k only (sim)")
ax.bar(x + 0.27, 100 * w ** 2 / np.sum(w ** 2), 0.27, color="#cccccc", edgecolor="k", label=r"theory $w_k^2/\Sigma w_i^2$")
ax.set_xticks(x, [f"k={k}\nw={wk:g}" for k, wk in zip(ks, w)])
ax.set(ylabel="share of in-band noise power [%]", title="Who contributes? (M = 5)")
ax.legend(fontsize=8)
ax = axs[1]
k8 = np.arange(8)
L8 = np.array([10 * np.log10(np.mean([10 ** (R[f"ff_single_M8_k{k}_s{s}"]["L_inband_dB"] / 10) for s in (0, 1)])) for k in k8])
w8 = weights(8)
th8 = L_flat(sig_ff ** 2) + numbers["T2_band_dB"] + 20 * np.log10(w8)
ax.plot(k8, th8, "k--o", ms=4, label=r"theory $L_{1FF} + 20\log_{10} w_k$")
ax.plot(k8, np.maximum(L8, -230), "o-", color=C_FF, label="simulation (FF k only)")
ax.axhspan(-235, -175, color="#f3d9cc", alpha=0.6)
ax.text(0.2, -222, "VCO model drops period changes < 1 as\n(resolution floor; noiseless run = −275 dBc/Hz)", fontsize=8)
ax.set(xlabel="FF index k (M = 8)", ylabel="in-band L(f), 0.2–1 MHz [dBc/Hz]", ylim=(-235, -135),
       title="One FF at a time, M = 8")
ax.legend(fontsize=8, loc="upper right")
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig3_per_ff.png"))

# ---------------- Fig 4: PFD spectra ----------------
fig, ax = plt.subplots(figsize=(8, 4.6))
for M, col in ((4, "#d9a38a"), (10, C_PFD)):
    f, L = spectrum([f"pfd_all_M{M}_s{s}" for s in range(3)])
    sel = (f > 1e5) & (f < 1.2e8)
    ax.semilogx(f[sel], L[sel], color=col, lw=1, label=f"PFDs noisy, M = {M} (sim)")
f, L = spectrum([f"ff_all_M5_s{s}" for s in range(3)])
sel = (f > 1e5) & (f < 1.2e8)
ax.semilogx(f[sel], L[sel], color=C_FF, lw=1, label="output FFs noisy, M = 5 (sim)")
ax.semilogx(fgrid, L_flat(sumw2(5) * 4 * sig_pfd ** 2) + 10 * np.log10(T2(fgrid)), "k--", lw=1.4,
            label=r"theory PFD: $4\sigma_{PFD}^2\,\Sigma w_i^2$")
ax.set(xlim=(1e5, 1.2e8), ylim=(-200, -125), xlabel="Offset frequency [Hz]", ylabel="L(f) [dBc/Hz]",
       title="PFD noise at the PLL output (integer mode, 3 seeds averaged)")
ax.legend(fontsize=8, loc="lower left")
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig4_pfd_spectra.png"))

# ---------------- Fig 5: closed loop ----------------
fig, ax = plt.subplots(figsize=(8, 3.6))
ax.semilogx(fgrid, 10 * np.log10(T2(fgrid)), color=C_TH)
ax.axvspan(2e5, 1e6, color="#cfe0f3", alpha=0.7, label="'in-band' averaging window 0.2–1 MHz")
ax.set(xlim=(1e4, 1e9), ylim=(-60, 5), xlabel="Offset frequency [Hz]", ylabel=r"$|T(f)|^2$ [dB]",
       title=r"Closed-loop transfer from feedback-path timing noise to output timing, $T = G/(1+G)$")
ax.legend(fontsize=8)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig5_closed_loop.png"))

json.dump(numbers, open(os.path.join(OUT, "theory_numbers.json"), "w"), indent=2)
for k, v in numbers.items():
    print(f"{k:28s} {v:.6g}")
