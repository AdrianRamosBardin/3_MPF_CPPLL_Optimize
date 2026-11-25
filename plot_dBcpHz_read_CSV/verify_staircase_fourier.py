"""Verify the complex Fourier series of rising/falling staircase sawtooths.

The waveform period is T = N*Tref, N = 2**alpha. Each value is held for
one Tref interval. The script computes coefficients in two ways:

1. Analytically:
       C_up[0] = (N-1)/(2N)
       C_up[k] = j/(2*pi*k),  k != 0 and k not divisible by N
       C_up[k] = 0,           k != 0 and k divisible by N
   For x_down[n] = (N-1-n)/N:
       C_down[0] = C_up[0], C_down[k] = -C_up[k] for k != 0.

2. Numerically, by densely sampling the continuous-time zero-order-held
   waveform and applying an FFT. With samples t_m = m*T/Ns:
       C[k] ~= FFT{x(t_m)}[k]/Ns

Outputs:
  staircase_fourier_verification.png
  staircase_fourier_coefficients.csv
"""

import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path

# -----------------------------------------------------------------------------
# User parameters
# -----------------------------------------------------------------------------
alpha = 4
Tref = 1.0
samples_per_Tref = 4096
K_plot = 3 * (2**alpha)
output_dir = Path(__file__).resolve().parent

# -----------------------------------------------------------------------------
# Waveform construction
# -----------------------------------------------------------------------------
N = 2**alpha
T = N * Tref
Ns = N * samples_per_Tref
fs = samples_per_Tref / Tref

# endpoint=False is important: t=T is the start of the next period.
t = np.arange(Ns) / fs
step_index = np.floor(t / Tref).astype(int)

x_up = step_index / N
# Falling convention A: exact reversed set of levels.
x_down = (N - 1 - step_index) / N

# -----------------------------------------------------------------------------
# FFT approximation of the complex Fourier-series coefficients
# -----------------------------------------------------------------------------
C_up_fft_raw = np.fft.fft(x_up) / Ns
C_down_fft_raw = np.fft.fft(x_down) / Ns

# Retrieve signed harmonic k from the ordinary FFT array.
def fft_coefficient(C_fft, k):
    return C_fft[k % len(C_fft)]


def analytic_up(k, N):
    if k == 0:
        return (N - 1) / (2 * N) + 0j
    if k % N == 0:
        return 0j
    return 1j / (2 * np.pi * k)


def analytic_down(k, N):
    if k == 0:
        return (N - 1) / (2 * N) + 0j
    if k % N == 0:
        return 0j
    return -1j / (2 * np.pi * k)


k_values = np.arange(-K_plot, K_plot + 1)
C_up_fft = np.array([fft_coefficient(C_up_fft_raw, k) for k in k_values])
C_down_fft = np.array([fft_coefficient(C_down_fft_raw, k) for k in k_values])
C_up_exact = np.array([analytic_up(k, N) for k in k_values])
C_down_exact = np.array([analytic_down(k, N) for k in k_values])

err_up = C_up_fft - C_up_exact
err_down = C_down_fft - C_down_exact

print(f"alpha = {alpha}, N = {N}, T = {T:g}, Ns = {Ns}")
print(f"Max |FFT - analytic|, rising  = {np.max(np.abs(err_up)):.4e}")
print(f"Max |FFT - analytic|, falling = {np.max(np.abs(err_down)):.4e}")
print()
print("Selected coefficients:")
print("  k       C_up analytic              C_up FFT                  abs error")
selected_k = sorted(set([-N, -3, -2, -1, 0, 1, 2, 3, N]))
for k in selected_k:
    ca = analytic_up(k, N)
    cf = fft_coefficient(C_up_fft_raw, k)
    print(f"{k:4d}  {ca.real:+.6e}{ca.imag:+.6e}j  "
          f"{cf.real:+.6e}{cf.imag:+.6e}j  {abs(cf-ca):.3e}")

# -----------------------------------------------------------------------------
# Save coefficient data
# -----------------------------------------------------------------------------
csv_path = output_dir / "staircase_fourier_coefficients.csv"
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
# Plots
# -----------------------------------------------------------------------------
fig, axes = plt.subplots(2, 2, figsize=(13, 8.5))

# Time-domain plot: one period.
ax = axes[0, 0]
ax.step(t / Tref, x_up, where="post", label="Rising")
ax.step(t / Tref, x_down, where="post", label="Falling")
ax.set_xlim(0, N)
ax.set_ylim(-0.05, 1.05)
ax.set_xlabel(r"Time $t/T_{ref}$")
ax.set_ylabel("Amplitude")
ax.set_title(f"One period, N = 2^alpha = {N}")
ax.grid(True, alpha=0.3)
ax.legend()

# Magnitude comparison.
ax = axes[0, 1]
ax.stem(k_values, np.abs(C_up_exact), linefmt="C0-", markerfmt="C0o", basefmt=" ",
        label="Analytic rising")
ax.plot(k_values, np.abs(C_up_fft), "C1x", label="FFT rising")
ax.set_xlabel("Harmonic index k")
ax.set_ylabel(r"$|C_k|$")
ax.set_title("Coefficient magnitude")
ax.grid(True, alpha=0.3)
ax.legend()

# Imaginary coefficients show the sign reversal clearly.
ax = axes[1, 0]
ax.plot(k_values, C_up_exact.imag, "C0o", fillstyle="none", label="Analytic rising")
ax.plot(k_values, C_up_fft.imag, "C0.", label="FFT rising")
ax.plot(k_values, C_down_exact.imag, "C3s", fillstyle="none", label="Analytic falling")
ax.plot(k_values, C_down_fft.imag, "C3x", label="FFT falling")
ax.set_xlabel("Harmonic index k")
ax.set_ylabel(r"Imaginary part of $C_k$")
ax.set_title("Complex coefficient comparison")
ax.grid(True, alpha=0.3)
ax.legend(ncol=2, fontsize=8)

# Numerical convergence/error.
ax = axes[1, 1]
ax.semilogy(k_values, np.maximum(np.abs(err_up), 1e-18), "C0o-", ms=3,
            label="Rising error")
ax.semilogy(k_values, np.maximum(np.abs(err_down), 1e-18), "C3s-", ms=3,
            label="Falling error")
ax.axvline(-N, color="0.5", ls="--", lw=1)
ax.axvline(N, color="0.5", ls="--", lw=1, label=r"Zeros at $k=+/-N$")
ax.set_xlabel("Harmonic index k")
ax.set_ylabel(r"$|C_{k,FFT}-C_{k,analytic}|$")
ax.set_title("FFT discretization error")
ax.grid(True, which="both", alpha=0.3)
ax.legend()

fig.suptitle("Verification of staircase complex Fourier-series coefficients")
fig.tight_layout()
figure_path = output_dir / "staircase_fourier_verification.png"
fig.savefig(figure_path, dpi=180, bbox_inches="tight")
plt.close(fig)

print(f"\nSaved plot: {figure_path}")
print(f"Saved CSV:  {csv_path}")
