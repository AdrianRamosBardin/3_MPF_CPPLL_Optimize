import numpy as np
import matplotlib.pyplot as plt
from scipy.signal import fftconvolve

# --------------------------------------------------
# Parameters
# --------------------------------------------------
fs = 1.0      # Normalized sampling frequency
m = 2         # Sigma-Delta modulator order
N = int(2**15)      # Number of frequency samples
n_conv = 1    # Number of successive convolutions

# --------------------------------------------------
# Frequency axis
# --------------------------------------------------
f = np.linspace(0, fs / 2, N)

# NTF magnitude:
# |1 - exp(-j2*pi*f/fs)|^m = (2*sin(pi*f/fs))^m
S = (2 * np.sin(np.pi * f / fs))**m

# Normalize for display
S = S / np.max(S)

# --------------------------------------------------
# Compute successive convolutions
# --------------------------------------------------
spectra = [S]

current = S.copy()

for _ in range(n_conv):
    current = fftconvolve(current, S, mode='full')
    current = current / np.max(current)
    spectra.append(current)

# --------------------------------------------------
# Plot
# --------------------------------------------------
plt.figure(figsize=(10, 6))

for k, spec in enumerate(spectra):

    # Adjust frequency axis after convolution
    f_conv = np.linspace(
        0,
        (fs / 2) * len(spec) / N,
        len(spec)
    )

    plt.plot(f_conv, spec, label=f'Convolution order {k}')

plt.title(f'Sigma-Delta Spectrum Convolution (m = {m})')
plt.xlabel('Normalized Frequency (f/fs)')
plt.ylabel('Normalized Amplitude')
plt.grid(True)
plt.legend()
plt.tight_layout()
plt.show()