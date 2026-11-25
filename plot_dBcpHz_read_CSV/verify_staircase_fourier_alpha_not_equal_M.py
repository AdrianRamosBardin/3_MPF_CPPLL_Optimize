"""Verify staircase Fourier coefficients for alpha != M.

Definitions
-----------
N = 2**alpha                  number of Tref intervals per period
L = 2**M                      nominal number of falling-ramp amplitude levels
T = N*Tref

The rising staircase changes every Tref:
    x_up[n] = n/N

The falling staircase is obtained by quantizing a descending ramp into L levels:
    level_index[n] = floor(n*L/N)
    x_down[n] = (L - 1 - level_index[n])/L

For M < alpha, every falling level is held for Q = N/L Tref intervals.
For M > alpha, there are more requested levels than clock intervals, so some
levels are skipped. This is unavoidable if the waveform is only allowed to
change at the Tref sampling instants.

The exact continuous-time coefficients of any Tref-held sequence x[n] are
computed as
    C[k] = H_zoh(k) * sum_n x[n] exp(-j*2*pi*k*n/N) / N
where
    H_zoh(k) = sinc(k/N) exp(-j*pi*k/N).

They are then checked against an FFT of a densely sampled time-domain waveform.
"""

from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

# -----------------------------------------------------------------------------
# User parameters. Default demonstrates alpha != M with M < alpha.
# -----------------------------------------------------------------------------
alpha = 5
M = 3
Tref = 1.0
samples_per_Tref = 4096
K_plot = 3 * (2**alpha)
output_dir = Path(__file__).resolve().parent

N = 2**alpha
L = 2**M
T = N * Tref
Ns = N * samples_per_Tref
fs = samples_per_Tref / Tref
omega0 = 2 * np.pi / T

if alpha == M:
    print("Note: alpha equals M. Change either parameter to test alpha != M.")
elif M < alpha:
    print(f"M < alpha: each falling level lasts Q = {N // L} Tref intervals.")
else:
    print("M > alpha: not all requested vertical levels can be visited because")
    print("there are fewer Tref intervals than amplitude levels. Levels are skipped.")

# -----------------------------------------------------------------------------
# One-period discrete level sequences
# -----------------------------------------------------------------------------
n = np.arange(N)
x_up_levels = n / N

# General mapping valid for M below, equal to, or above alpha.
falling_level_index = np.floor(n * L / N).astype(int)
x_down_levels = (L - 1 - falling_level_index) / L

# Dense zero-order-held continuous-time representation.
t = np.arange(Ns) / fs
clock_index = np.floor(t / Tref).astype(int)
x_up = x_up_levels[clock_index]
x_down = x_down_levels[clock_index]

# -----------------------------------------------------------------------------
# Exact coefficient from the finite level sequence plus ZOH factor
# -----------------------------------------------------------------------------
def zoh_factor(k, N):
    # np.sinc(u) = sin(pi*u)/(pi*u)
    return np.sinc(k / N) * np.exp(-1j * np.pi * k / N)


def coefficient_from_levels(levels, k):
    n_local = np.arange(len(levels))
    discrete_sum = np.sum(levels * np.exp(-1j * 2 * np.pi * k * n_local / N))
    return zoh_factor(k, N) * discrete_sum / N


# Optional closed form for the falling waveform when M < alpha.
# Q = N/L and each of the L levels is held for Q clock periods.
def falling_coefficient_closed_form(k):
    if M >= alpha:
        return np.nan + 1j * np.nan
    Q = N // L
    if k == 0:
        return (L - 1) / (2 * L) + 0j

    # DFT of Q repeated samples per amplitude level, followed by the Tref ZOH.
    r = np.arange(L)
    level_values = (L - 1 - r) / L
    level_sum = np.sum(level_values * np.exp(-1j * 2 * np.pi * k * r / L))
    repeat_sum = np.sum(np.exp(-1j * 2 * np.pi * k * np.arange(Q) / N))
    return zoh_factor(k, N) * repeat_sum * level_sum / N


# -----------------------------------------------------------------------------
# FFT estimate from dense time-domain samples
# -----------------------------------------------------------------------------
C_up_fft_raw = np.fft.fft(x_up) / Ns
C_down_fft_raw = np.fft.fft(x_down) / Ns


def fft_coefficient(C_fft, k):
    return C_fft[k % len(C_fft)]


k_values = np.arange(-K_plot, K_plot + 1)
C_up_exact = np.array([coefficient_from_levels(x_up_levels, k) for k in k_values])
C_down_exact = np.array([coefficient_from_levels(x_down_levels, k) for k in k_values])
C_up_fft = np.array([fft_coefficient(C_up_fft_raw, k) for k in k_values])
C_down_fft = np.array([fft_coefficient(C_down_fft_raw, k) for k in k_values])

err_up = C_up_fft - C_up_exact
err_down = C_down_fft - C_down_exact

print(f"\nalpha={alpha}, M={M}, N={N}, L={L}, period={T:g} Tref-units")
print(f"Rising average:  exact={C_up_exact[k_values == 0][0].real:.9f}")
print(f"Falling average: exact={C_down_exact[k_values == 0][0].real:.9f}")
print(f"Max rising FFT error:  {np.max(np.abs(err_up)):.4e}")
print(f"Max falling FFT error: {np.max(np.abs(err_down)):.4e}")

if M < alpha:
    C_down_closed = np.array([falling_coefficient_closed_form(k) for k in k_values])
    closed_error = np.max(np.abs(C_down_closed - C_down_exact))
    print(f"Max closed-form vs finite-sum error: {closed_error:.4e}")

print("\nSelected falling coefficients:")
print("  k       exact coefficient             FFT coefficient               abs error")
selected_k = sorted(set([-N, -L, -3, -2, -1, 0, 1, 2, 3, L, N]))
for k in selected_k:
    ce = coefficient_from_levels(x_down_levels, k)
    cf = fft_coefficient(C_down_fft_raw, k)
    print(f"{k:4d}  {ce.real:+.6e}{ce.imag:+.6e}j  "
          f"{cf.real:+.6e}{cf.imag:+.6e}j  {abs(cf-ce):.3e}")

# -----------------------------------------------------------------------------
# Save coefficient data
# -----------------------------------------------------------------------------
csv_path = output_dir / "staircase_fourier_alpha_not_equal_M_coefficients.csv"
header = (
    "k,up_exact_real,up_exact_imag,up_fft_real,up_fft_imag,up_abs_error,"
    "down_exact_real,down_exact_imag,down_fft_real,down_fft_imag,down_abs_error"
)
data = np.column_stack([
    k_values,
    C_up_exact.real, C_up_exact.imag,
    C_up_fft.real, C_up_fft.imag, np.abs(err_up),
    C_down_exact.real, C_down_exact.imag,
    C_down_fft.real, C_down_fft.imag, np.abs(err_down),
])
np.savetxt(csv_path, data, delimiter=",", header=header, comments="")

# -----------------------------------------------------------------------------
# Plot
# -----------------------------------------------------------------------------
fig, axes = plt.subplots(2, 2, figsize=(13, 8.5))

ax = axes[0, 0]
ax.step(np.arange(N + 1), np.r_[x_up_levels, x_up_levels[-1]], where="post", label="Rising")
ax.step(np.arange(N + 1), np.r_[x_down_levels, x_down_levels[-1]], where="post", label="Falling")
ax.set_xlim(0, N)
ax.set_ylim(-0.05, 1.05)
ax.set_xlabel(r"Time $t/T_{ref}$")
ax.set_ylabel("Amplitude")
ax.set_title(f"Time domain: alpha={alpha}, M={M}, N={N}, L={L}")
ax.grid(True, alpha=0.3)
ax.legend()

ax = axes[0, 1]
ax.set_yscale('log')
#ax.plot(k_values, np.abs(C_down_exact), "C3o", fillstyle="none", ms=4, label="Exact falling")
ax.plot(k_values, np.abs(C_down_fft), "C0x", ms=4, label="FFT falling")
ax.set_xlabel("Harmonic index k")
ax.set_ylabel(r"$|C_k|$")
ax.set_title("Falling-ramp coefficient magnitude")
ax.grid(True, alpha=0.3)
ax.legend()

ax = axes[1, 0]
ax.plot(k_values, C_down_exact.real, "C2o", fillstyle="none", ms=4, label="Exact real")
ax.plot(k_values, C_down_fft.real, "C2.", ms=3, label="FFT real")
ax.plot(k_values, C_down_exact.imag, "C4s", fillstyle="none", ms=4, label="Exact imaginary")
ax.plot(k_values, C_down_fft.imag, "C4x", ms=4, label="FFT imaginary")
ax.set_xlabel("Harmonic index k")
ax.set_ylabel(r"Coefficient component")
ax.set_title("Complex falling-ramp coefficients")
ax.grid(True, alpha=0.3)
ax.legend(ncol=2, fontsize=8)

ax = axes[1, 1]
ax.semilogy(k_values, np.maximum(np.abs(err_up), 1e-18), label="Rising FFT error")
ax.semilogy(k_values, np.maximum(np.abs(err_down), 1e-18), label="Falling FFT error")
ax.set_xlabel("Harmonic index k")
ax.set_ylabel("Absolute error")
ax.set_title("Dense time-domain FFT error")
ax.grid(True, which="both", alpha=0.3)
ax.legend()

fig.suptitle("Fourier verification for alpha != M")
fig.tight_layout()
figure_path = output_dir / "staircase_fourier_alpha_not_equal_M.png"
fig.savefig(figure_path, dpi=180, bbox_inches="tight")
plt.close(fig)

print(f"\nSaved plot: {figure_path}")
print(f"Saved CSV:  {csv_path}")
