"""Verify the Fourier series of the difference between two staircase ramps.

The script extends the alpha != M case:

    y(t) = x_up(t) - x_down(t)

where
    N = 2**alpha         Tref intervals per period
    L = 2**M             falling-ramp amplitude levels
    T = N*Tref

Rising sequence:
    x_up[n] = n/N

Descending sequence:
    x_down[n] = (L - 1 - floor(n*L/N))/L

The coefficients of y(t) are computed in three ways:

1. Exact coefficient from the time-domain difference sequence y[n].
2. Difference of the separately computed exact coefficients:
       C_y[k] = C_up[k] - C_down[k]
3. Dense time-domain FFT of y(t).

The script also checks that FFT{x_up - x_down} equals FFT{x_up} - FFT{x_down}.
"""

from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

# -----------------------------------------------------------------------------
# User parameters
# -----------------------------------------------------------------------------
alpha = 9
M = 3
Tref = 1.0
samples_per_Tref = 4096
K_plot = 3 * (2**alpha)
output_dir = Path(__file__).resolve().parent

# -----------------------------------------------------------------------------
# Basic dimensions
# -----------------------------------------------------------------------------
N = 2**alpha
L = 2**M
T = N * Tref
Ns = N * samples_per_Tref
fs = samples_per_Tref / Tref

if alpha == M:
    print("Note: alpha equals M. Change either parameter to test alpha != M.")
elif M < alpha:
    print(f"M < alpha: each descending level lasts {N // L} Tref intervals.")
else:
    print("M > alpha: there are more descending levels than Tref intervals.")
    print("The clocked waveform therefore skips some amplitude levels.")

# -----------------------------------------------------------------------------
# Clock-domain waveform values over one period
# -----------------------------------------------------------------------------
n = np.arange(N)

x_up_levels = n / N
falling_level_index = np.floor(n * L / N).astype(int)
x_down_levels = (L - 1 - falling_level_index) / L

# Required subtraction in the time domain.
y_levels = x_up_levels + x_down_levels

# Dense, zero-order-held time-domain signals.
t = np.arange(Ns) / fs
clock_index = np.floor(t / Tref).astype(int)

x_up = x_up_levels[clock_index]
x_down = x_down_levels[clock_index]
y = x_up + x_down

# -----------------------------------------------------------------------------
# Exact continuous-time Fourier coefficient of a Tref-held sequence
# -----------------------------------------------------------------------------
def zoh_factor(k, number_of_intervals):
    """Fourier response of a Tref-wide zero-order hold."""
    return (
        np.sinc(k / number_of_intervals)
        * np.exp(-1j * np.pi * k / number_of_intervals)
    )


def coefficient_from_levels(levels, k):
    """Exact coefficient from one period of held clock-domain values."""
    sample_index = np.arange(len(levels))
    dft_sum = np.sum(
        levels * np.exp(-1j * 2 * np.pi * k * sample_index / N)
    )
    return zoh_factor(k, N) * dft_sum / N


# -----------------------------------------------------------------------------
# Dense FFT coefficients
# -----------------------------------------------------------------------------
C_up_fft_raw = np.fft.fft(x_up) / Ns
C_down_fft_raw = np.fft.fft(x_down) / Ns
C_y_fft_raw = np.fft.fft(y) / Ns


def fft_coefficient(C_fft, k):
    """Return signed harmonic k from an ordinary unshifted FFT array."""
    return C_fft[k % len(C_fft)]


k_values = np.arange(-K_plot, K_plot + 1)

# Exact coefficients of the separate signals.
C_up_exact = np.array([
    coefficient_from_levels(x_up_levels, k) for k in k_values
])
C_down_exact = np.array([
    coefficient_from_levels(x_down_levels, k) for k in k_values
])

# Route 1: exact coefficients computed directly from y[n].
C_y_exact_direct = np.array([
    coefficient_from_levels(y_levels, k) for k in k_values
])

# Route 2: use Fourier-series linearity.
C_y_exact_difference = C_up_exact - C_down_exact

# Route 3: FFT of the dense time-domain difference.
C_y_fft = np.array([
    fft_coefficient(C_y_fft_raw, k) for k in k_values
])

# Independent FFT subtraction check.
C_up_fft = np.array([
    fft_coefficient(C_up_fft_raw, k) for k in k_values
])
C_down_fft = np.array([
    fft_coefficient(C_down_fft_raw, k) for k in k_values
])
C_y_fft_difference = C_up_fft - C_down_fft

# -----------------------------------------------------------------------------
# Consistency checks
# -----------------------------------------------------------------------------
err_linearity_exact = C_y_exact_direct + C_y_exact_difference
err_fft_vs_exact = C_y_fft - C_y_exact_direct
err_linearity_fft = C_y_fft - C_y_fft_difference

print(f"\nalpha={alpha}, M={M}, N={N}, L={L}, T={T:g}")
print(f"Mean rising ramp:       {np.mean(x_up_levels):+.9f}")
print(f"Mean descending ramp:   {np.mean(x_down_levels):+.9f}")
print(f"Mean difference signal: {np.mean(y_levels):+.9f}")
print()
print("Maximum consistency errors")
print(f"Exact direct vs coefficient subtraction: {np.max(np.abs(err_linearity_exact)):.4e}")
print(f"FFT of difference vs exact coefficient:  {np.max(np.abs(err_fft_vs_exact)):.4e}")
print(f"FFT of difference vs FFT subtraction:    {np.max(np.abs(err_linearity_fft)):.4e}")

print("\nSelected coefficients of y(t) = x_up(t) - x_down(t):")
print("  k       exact direct                  exact subtraction             FFT")
selected_k = sorted(set([-N, -L, -3, -2, -1, 0, 1, 2, 3, L, N]))
for k in selected_k:
    idx = np.where(k_values == k)[0][0]
    cd = C_y_exact_direct[idx]
    cs = C_y_exact_difference[idx]
    cf = C_y_fft[idx]
    print(
        f"{k:4d}  {cd.real:+.6e}{cd.imag:+.6e}j  "
        f"{cs.real:+.6e}{cs.imag:+.6e}j  "
        f"{cf.real:+.6e}{cf.imag:+.6e}j"
    )

# -----------------------------------------------------------------------------
# Save coefficient data
# -----------------------------------------------------------------------------
csv_path = output_dir / "staircase_difference_fourier_coefficients.csv"
header = (
    "k,y_exact_direct_real,y_exact_direct_imag,"
    "y_exact_subtraction_real,y_exact_subtraction_imag,"
    "y_fft_real,y_fft_imag,fft_vs_exact_abs_error,"
    "exact_linearity_abs_error,fft_linearity_abs_error"
)

data = np.column_stack([
    k_values,
    C_y_exact_direct.real,
    C_y_exact_direct.imag,
    C_y_exact_difference.real,
    C_y_exact_difference.imag,
    C_y_fft.real,
    C_y_fft.imag,
    np.abs(err_fft_vs_exact),
    np.abs(err_linearity_exact),
    np.abs(err_linearity_fft),
])
np.savetxt(csv_path, data, delimiter=",", header=header, comments="")

# -----------------------------------------------------------------------------
# Plots
# -----------------------------------------------------------------------------
fig, axes = plt.subplots(2, 2, figsize=(13.5, 8.7))

# Time-domain waveforms.
ax = axes[0, 0]
time_steps = np.arange(N + 1)
ax.step(time_steps, np.r_[x_up_levels, x_up_levels[-1]], where="post", label="Rising")
ax.step(time_steps, np.r_[x_down_levels, x_down_levels[-1]], where="post", label="Descending")
ax.step(time_steps, np.r_[y_levels, y_levels[-1]], where="post", linewidth=2.2,
        label="Difference: rising - descending")
ax.axhline(0, color="black", linewidth=0.8)
ax.set_xlim(0, N)
ax.set_xlabel(r"Time $t/T_{ref}$")
ax.set_ylabel("Amplitude")
ax.set_title(f"Time-domain subtraction: alpha={alpha}, M={M}")
ax.grid(True, alpha=0.3)
ax.legend(fontsize=8)

# Magnitude comparison.
ax = axes[0, 1]
ax.set_yscale('log')
ax.plot(k_values, np.abs(C_y_exact_direct), "C0o", fillstyle="none", ms=4,
        label="Exact from difference")
ax.plot(k_values, np.abs(C_y_exact_difference), "C2+", ms=5,
        label="Exact coefficient subtraction")
ax.plot(k_values, np.abs(C_y_fft), "C3x", ms=4,
        label="FFT of time-domain difference")
ax.set_xlabel("Harmonic index k")
ax.set_ylabel(r"$|C_{y,k}|$")
ax.set_title("Difference-signal coefficient magnitude")
ax.grid(True, alpha=0.3)
ax.legend(fontsize=8)

# Real and imaginary parts.
ax = axes[1, 0]
ax.set_yscale('log')
ax.plot(k_values, C_y_exact_direct.real, "C0o", fillstyle="none", ms=4,
        label="Exact real")
ax.plot(k_values, C_y_fft.real, "C0.", ms=3, label="FFT real")
ax.plot(k_values, C_y_exact_direct.imag, "C4s", fillstyle="none", ms=4,
        label="Exact imaginary")
ax.plot(k_values, C_y_fft.imag, "C4x", ms=4, label="FFT imaginary")
ax.set_xlabel("Harmonic index k")
ax.set_ylabel("Coefficient component")
ax.set_title("Complex coefficients of the difference")
ax.grid(True, alpha=0.3)
ax.legend(ncol=2, fontsize=8)

# Error checks.
ax = axes[1, 1]
ax.semilogy(k_values, np.maximum(np.abs(err_fft_vs_exact), 1e-18),
            label="FFT vs exact")
ax.semilogy(k_values, np.maximum(np.abs(err_linearity_exact), 1e-18),
            label="Exact linearity error")
ax.semilogy(k_values, np.maximum(np.abs(err_linearity_fft), 1e-18),
            label="FFT linearity error")
ax.set_xlabel("Harmonic index k")
ax.set_ylabel("Absolute error")
ax.set_title("Consistency checks")
ax.grid(True, which="both", alpha=0.3)
ax.legend(fontsize=8)

fig.suptitle(r"Fourier verification of $y(t)=x_{up}(t)-x_{down}(t)$")
fig.tight_layout()
figure_path = output_dir / "staircase_difference_fourier_verification.png"
fig.savefig(figure_path, dpi=180, bbox_inches="tight")
plt.close(fig)

print(f"\nSaved plot:  {figure_path}")
print(f"Saved CSV:   {csv_path}")
