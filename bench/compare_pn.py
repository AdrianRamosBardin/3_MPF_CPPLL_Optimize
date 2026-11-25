"""Compare phase noise / jitter of two timestamp files (e.g. legacy vs buffered noise).

    python bench/compare_pn.py bench/out/A.npy bench/out/B.npy [--skip 3e-6]

Uses the same phase-error extraction as plot_dBcpHz_read_CSV.py (timestamps in attoseconds,
period differences -> cumulative phase, linear detrend), then Welch with Hann window.
"""
import argparse

import numpy as np
from scipy.signal import welch


def phase_error(stamps_as, skip_s):
    t = np.asarray(stamps_as, dtype=float) * 1e-18
    t = t[np.argmax(t >= skip_s):]
    per = np.diff(t)
    avg = per.mean()
    c2c = per - avg
    c2c -= c2c.mean()
    ph = 2 * np.pi / avg * np.cumsum(c2c)
    n = np.arange(len(ph))
    ph -= np.polyval(np.polyfit(n, ph, 1), n)
    ph -= ph.mean()
    return ph, 1.0 / avg


def analyse(path, skip):
    ph, f0 = phase_error(np.load(path), skip)
    nper = 2 ** (int(np.ceil(np.log2(len(ph) / 4))) - 1)
    f, s = welch(ph, fs=f0, window="hann", nperseg=nper, noverlap=nper // 2, detrend=False)
    L = 10 * np.log10(np.maximum(s / 2, 1e-300))
    jit = np.sqrt(np.mean((ph / (2 * np.pi * f0)) ** 2))
    return f, L, jit, f0


ap = argparse.ArgumentParser()
ap.add_argument("a")
ap.add_argument("b")
ap.add_argument("--skip", type=float, default=3e-6)
args = ap.parse_args()

fa, La, ja, f0a = analyse(args.a, args.skip)
fb, Lb, jb, f0b = analyse(args.b, args.skip)
print(f"f0          : {f0a / 1e9:.6f} GHz  vs  {f0b / 1e9:.6f} GHz")
print(f"RMS jitter  : {ja * 1e15:.1f} fs  vs  {jb * 1e15:.1f} fs   ({100 * (jb - ja) / ja:+.1f} %)")
edges = [1e6, 3e6, 10e6, 30e6, 100e6, 300e6, 1e9, 3e9]
print("band-averaged L(f) [dBc/Hz]:")
for lo, hi in zip(edges[:-1], edges[1:]):
    ma = (fa >= lo) & (fa < hi)
    mb = (fb >= lo) & (fb < hi)
    if ma.any() and mb.any():
        la = 10 * np.log10(np.mean(10 ** (La[ma] / 10)))
        lb = 10 * np.log10(np.mean(10 ** (Lb[mb] / 10)))
        print(f"  {lo / 1e6:7.0f}-{hi / 1e6:<6.0f} MHz : {la:8.2f}  vs  {lb:8.2f}   diff {lb - la:+.2f} dB")
