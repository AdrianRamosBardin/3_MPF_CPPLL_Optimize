"""Statistical validation: buffered vs legacy noise sources (speed, moments, PSD).

    python bench/validate_noise.py            # 2**20 samples x 8 seeds
"""
import os
import sys
import time

import numpy as np
from scipy.signal import welch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "multipath_model_cppll"))
from common.helpers.noise import noise_buffered, noise_legacy  # noqa: E402

N = 1 << 20
SEEDS = range(8)
FS = 1.0
NPERSEG = 1 << 14


def draw(cls, method, seed, n):
    src = cls(seed, pinkNrows=32)
    f = getattr(src, method)
    t0 = time.perf_counter()
    x = np.fromiter((f() for _ in range(n)), dtype=float, count=n)
    return x, (time.perf_counter() - t0) / n


def psd_avg(cls, method):
    acc, cost, xs = 0.0, [], []
    for s in SEEDS:
        x, c = draw(cls, method, s, N)
        cost.append(c)
        xs.append(x)
        f, p = welch(x - x.mean(), fs=FS, nperseg=NPERSEG)
        acc = acc + p
    return f, acc / len(SEEDS), float(np.median(cost)), np.concatenate(xs)


def slope_db_per_dec(f, p, lo, hi):
    m = (f > lo) & (f < hi)
    return np.polyfit(np.log10(f[m]), 10 * np.log10(p[m]), 1)[0]


ok = True
for method in ("whiteNoiseGenerator", "pinkNoiseGenerator"):
    f, p_leg, c_leg, x_leg = psd_avg(noise_legacy, method)
    _, p_buf, c_buf, x_buf = psd_avg(noise_buffered, method)
    band = (f > 1e-3) & (f < 0.4)
    level_diff_db = 10 * np.log10(np.mean(p_buf[band]) / np.mean(p_leg[band]))
    print(f"\n== {method} ==")
    print(f"  cost / call  : legacy {c_leg * 1e6:6.3f} us   buffered {c_buf * 1e6:6.3f} us   speed-up {c_leg / c_buf:5.1f}x")
    print(f"  mean         : legacy {x_leg.mean():+.4f}      buffered {x_buf.mean():+.4f}")
    print(f"  std          : legacy {x_leg.std():.4f}       buffered {x_buf.std():.4f}")
    print(f"  PSD level    : buffered - legacy = {level_diff_db:+.3f} dB (avg over band)")
    if method.startswith("pink"):
        s_leg = slope_db_per_dec(f, p_leg, 1e-3, 1e-1)
        s_buf = slope_db_per_dec(f, p_buf, 1e-3, 1e-1)
        print(f"  PSD slope    : legacy {s_leg:.2f} dB/dec   buffered {s_buf:.2f} dB/dec  (ideal 1/f: -10)")
        ok &= abs(s_leg - s_buf) < 0.5
    ok &= abs(level_diff_db) < 0.2

print("\nRESULT:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
