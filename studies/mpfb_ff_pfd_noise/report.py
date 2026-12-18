"""Tables + plots for run_study.py results (out/results.json -> stdout, out/*.png)."""
import json
import os
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
R = [r for r in json.load(open(os.path.join(OUT, "results.json"))) if not r.get("error")]


def lin(db):
    return 10 ** (np.asarray(db) / 10)


def db(x):
    return 10 * np.log10(x)


def group(g, key):
    d = defaultdict(list)
    for r in R:
        if r["group"] == g:
            d[r[key]].append(r)
    return dict(sorted(d.items()))


def stats(rs, metric):
    v = lin([r[metric] for r in rs])
    return db(v.mean()), (db(v.max()) - db(v.min())) / 2 if len(v) > 1 else 0.0


def jit(rs):
    v = np.array([r["jit_100k_100M_fs"] for r in rs])
    return np.sqrt(np.mean(v ** 2)), v.std()


def sumw2(r):
    w = np.array(r["cp_weights"])
    return float(np.sum(w ** 2)), w


print("=" * 100)
noiseless = [r for r in R if r["group"] == "noiseless"]
for r in noiseless:
    print(f"noiseless M={r['M']}: L_inband {r['L_inband_dB']:.1f} dBc/Hz, jitter {r['jit_100k_100M_fs']:.2e} fs, "
          f"N measured {r['N_measured']:.9f}  -> integer mode, no quantization noise")

for g, title in (("ff_all", "ALL output FFs noisy (independent seeds), retimer FFs + all other blocks noiseless"),
                 ("pfd_all", "ALL PFDs noisy, everything else noiseless")):
    print("=" * 100)
    print(title)
    rows = group(g, "M")
    ref = None
    print(f"{'M':>3} {'seeds':>5} {'L 0.2-1MHz [dBc/Hz]':>22} {'L 1-3MHz':>10} {'L 10-30MHz':>11} {'jitter 100k-100M [fs]':>22}"
          f" {'sum w^2':>8} {'theory vs M=4':>14} {'sim vs M=4':>11}")
    for M, rs in rows.items():
        L, dL = stats(rs, "L_inband_dB")
        L2, _ = stats(rs, "L_1M_3M_dB")
        L3, _ = stats(rs, "L_10M_30M_dB")
        j, dj = jit(rs)
        s2, _ = sumw2(rs[0])
        if ref is None:
            ref = (L, s2)
        dup = max(r["duplicate_seeds"] for r in rs)
        print(f"{M:3d} {len(rs):5d} {L:15.2f} ±{dL:4.2f} {L2:10.2f} {L3:11.2f} {j:15.2f} ±{dj:4.2f}"
              f" {s2:8.4f} {db(s2 / ref[1]):+13.2f} {L - ref[0]:+10.2f}" + (f"  DUP SEEDS {dup}" if dup else ""))

print("=" * 100)
print("Independent vs fully correlated output FFs (correlated = all FFs share one seed = one FF driving every path)")
corr = group("ff_corr", "M")
alls = group("ff_all", "M")
for M, rs in corr.items():
    Lc, _ = stats(rs, "L_inband_dB")
    La, _ = stats(alls[M], "L_inband_dB")
    s2, _ = sumw2(rs[0])
    print(f"M={M}: correlated {Lc:.2f}, independent {La:.2f} dBc/Hz -> independent - correlated = {La - Lc:+.2f} dB"
          f"  (theory 10log(sum w^2) = {db(s2):+.2f} dB)")

for g, title in (("ff_single", "ONE output FF noisy at a time"), ("pfd_single", "ONE PFD noisy at a time")):
    print("=" * 100)
    print(title + "  (share = power of that FF / sum over FFs; theory = w_k^2 / sum w^2, w = CP branch weight)")
    byM = defaultdict(lambda: defaultdict(list))
    for r in R:
        if r["group"] == g:
            byM[r["M"]][r["ff"]].append(r)
    for M in sorted(byM):
        ks = sorted(byM[M])
        P = np.array([lin([r["L_inband_dB"] for r in byM[M][k]]).mean() for k in ks])
        s2, w = sumw2(byM[M][ks[0]][0])
        allL = stats(alls.get(M, []) if g == "ff_single" else group("pfd_all", "M").get(M, []), "L_inband_dB")[0] \
            if (alls.get(M) if g == "ff_single" else group("pfd_all", "M").get(M)) else float("nan")
        print(f" M={M}: sum of single-FF powers {db(P.sum()):.2f} dBc/Hz vs all-noisy {allL:.2f} dBc/Hz")
        print(f"   {'k':>2} {'CP weight':>9} {'L_inband':>9} {'share sim':>10} {'share theory':>13}")
        for k, p in zip(ks, P):
            print(f"   {k:2d} {w[k]:9.4f} {db(p):9.2f} {100 * p / P.sum():9.1f}% {100 * w[k] ** 2 / s2:12.1f}%")

# ---------------------------------------------------------------- plots
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axs = plt.subplots(1, 3, figsize=(17, 5))
    for ax, g, title in ((axs[0], "ff_all", "Output FFs noisy"), (axs[1], "pfd_all", "PFDs noisy")):
        for M, rs in group(g, "M").items():
            f = np.array(rs[0]["f"])
            L = db(np.mean([lin(r["L"]) for r in rs], axis=0))
            ax.semilogx(f, L, label=f"M={M}", lw=1)
        ax.set(title=f"{title}: L(f) at the PLL output (seed avg.)", xlabel="Offset [Hz]", ylabel="L(f) [dBc/Hz]",
               xlim=(1e5, 1e9))
        ax.grid(True, which="both", alpha=0.3)
        ax.legend(fontsize=8)
    ax = axs[2]
    for g, lab, mk in (("ff_all", "output FFs", "o"), ("pfd_all", "PFDs", "s")):
        rows = group(g, "M")
        Ms = list(rows)
        L = [stats(rows[M], "L_inband_dB")[0] for M in Ms]
        th = [db(sumw2(rows[M][0])[0]) for M in Ms]
        ax.plot(Ms, np.array(L) - L[0], mk + "-", label=f"{lab}: simulation")
        ax.plot(Ms, np.array(th) - th[0], mk + "--", alpha=0.6, label=f"{lab}: theory sum w^2")
    ax.set(title="In-band (0.2-1 MHz) level vs MPFB order, rel. to M=4", xlabel="MPFB order M", ylabel="dB")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "pn_vs_M.png"), dpi=120)
    print(f"\nplot -> {os.path.join(OUT, 'pn_vs_M.png')}")
except Exception as e:
    print("plot skipped:", e)
