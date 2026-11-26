| date | run | wall [s] | us/VCO edge | status | note |
|---|---|---|---|---|---|
| 2026-11-25 18:37 | Pxtn_clean_2000 | 5.46 | 54.7 | golden saved | baseline |
| 2026-11-25 18:37 | sPxtn_clean_2000 | 5.88 | 58.9 | golden saved | baseline |
| 2026-11-25 18:39 | Pxtn_clean_2000 | 6.41 | 64.2 | MATCH | after pink float fix |
| 2026-11-25 18:39 | sPxtn_clean_2000 | 6.93 | 69.3 | MATCH | after pink float fix |
| 2026-11-25 18:39 | Pxtn_noise_2000 | 12.31 | 123.1 | golden saved | baseline (pink float fix) |
| 2026-11-25 18:39 | sPxtn_noise_2000 | 13.19 | 132.0 | golden saved | baseline (pink float fix) |
| 2026-11-25 18:39 | Pxtn_noise_500 | 11.61 | 465.2 |  | profile |
| 2026-11-25 18:39 | Pxtn_noise_2000 | 12.01 | 120.2 | MATCH | determinism recheck |
| 2026-11-25 18:42 | Pxtn_noise_2000 | 12.13 | 121.4 | MATCH | legacy after noise rewrite |
| 2026-11-25 18:42 | sPxtn_noise_2000 | 12.67 | 126.8 | MATCH | legacy after noise rewrite |
| 2026-11-25 18:52 | Pxtn_noise-buffered_10000 | 43.89 | 87.8 |  | PN compare buffered |
| 2026-11-25 18:53 | Pxtn_noise_10000 | 54.77 | 109.5 |  | PN compare legacy |
| 2026-11-25 18:54 | Pxtn_noise_2000 | 14.72 | 147.3 | MATCH | after seed offset |
| 2026-11-25 18:54 | Pxtn_noise-buffered_10000_noise_seed_offset-2000 | 54.44 | 108.9 |  | PN MC |
| 2026-11-25 18:54 | Pxtn_noise-buffered_10000_noise_seed_offset-1000 | 54.66 | 109.3 |  | PN MC |
| 2026-11-25 18:55 | Pxtn_noise_10000_noise_seed_offset-1000 | 67.45 | 134.9 |  | PN MC |
| 2026-11-25 18:55 | Pxtn_noise_10000_noise_seed_offset-2000 | 67.78 | 135.6 |  | PN MC |
| 2026-11-25 18:56 | Pxtn_clean_2000 | 5.17 | 51.7 | MATCH | 2.1 transport delay |
| 2026-11-25 18:56 | sPxtn_clean_2000 | 5.60 | 56.0 | MATCH | 2.1 transport delay |
| 2026-11-25 18:56 | Pxtn_noise_2000 | 11.37 | 113.7 | MATCH | 2.1 transport delay |
| 2026-11-25 18:56 | sPxtn_noise_2000 | 12.08 | 120.9 | MATCH | 2.1 transport delay |
| 2026-11-25 18:57 | Pxtn_noise-buffered_500 | 8.26 | 331.0 |  |  |
| 2026-11-25 18:57 | Pxtn_clean_500 | 4.64 | 185.9 |  |  |
| 2026-11-25 18:57 | Pxtn_noise-buffered_500 | 7.72 | 309.4 |  |  |
| 2026-11-25 19:00 | Pxtn_clean_2000 | 3.00 | 30.0 | MATCH | 2.x safe batch |
| 2026-11-25 19:00 | sPxtn_clean_2000 | 3.25 | 32.6 | MATCH | 2.x safe batch |
| 2026-11-25 19:00 | Pxtn_noise_2000 | 8.22 | 82.3 | MATCH | 2.x safe batch |
| 2026-11-25 19:00 | sPxtn_noise_2000 | 8.54 | 85.4 | MATCH | 2.x safe batch |
| 2026-11-25 19:00 | Pxtn_noise-buffered_2000 | 5.17 | 51.8 |  | after 2.x, buffered |
| 2026-11-25 19:00 | Pxtn_clean_2000 | 2.72 | 27.2 | MATCH | myhdl_speedups |
| 2026-11-25 19:00 | sPxtn_clean_2000 | 2.98 | 29.9 | MATCH | myhdl_speedups |
| 2026-11-25 19:01 | Pxtn_noise_2000 | 7.78 | 77.9 | MATCH | myhdl_speedups |
| 2026-11-25 19:01 | sPxtn_noise_2000 | 8.10 | 81.0 | MATCH | myhdl_speedups |
| 2026-11-25 19:01 | Pxtn_noise-buffered_2000_myhdl_speedups-False | 5.20 | 52.0 |  | A/B off |
| 2026-11-25 19:01 | Pxtn_noise-buffered_2000 | 5.21 | 52.2 |  | A/B on |
| 2026-11-25 19:02 | Pxtn_clean_2000 | 2.58 | 25.9 | MATCH | CP gating + FF wait |
| 2026-11-25 19:02 | sPxtn_clean_2000 | 2.79 | 28.0 | MATCH | CP gating + FF wait |
| 2026-11-25 19:02 | Pxtn_noise_2000 | 6.10 | 61.0 | MATCH | CP gating + FF wait |
| 2026-11-25 19:02 | sPxtn_noise_2000 | 6.26 | 62.6 | MATCH | CP gating + FF wait |
| 2026-11-25 19:02 | Pxtn_noise-buffered_2000 | 3.51 | 35.1 |  | after CP gating + FF wait |
| 2026-11-25 19:02 | sPxtn_noise-buffered_2000 | 3.84 | 38.4 |  | after CP gating + FF wait |
| 2026-11-25 19:03 | Pxtn_noise-buffered_500 | 3.74 | 150.1 |  |  |
| 2026-11-25 19:03 | Pxtn_noise-buffered_300 | 0.87 | 58.5 |  |  |
| 2026-11-25 19:09 | Pxtn_clean_2000 | 2.06 | 20.7 | MATCH | PyPy 3.11 |
| 2026-11-25 19:09 | sPxtn_clean_2000 | 2.23 | 22.3 | MATCH | PyPy 3.11 |
| 2026-11-25 19:10 | sPxtn_noise_2000 | 25.43 | 254.4 | MATCH | PyPy 3.11 |
| 2026-11-25 19:10 | Pxtn_noise_2000 | 25.65 | 256.6 | MATCH | PyPy 3.11 |
| 2026-11-25 19:10 | Pxtn_noise-buffered_10000 | 14.53 | 29.1 |  | 10k buffered .pypy_env |
| 2026-11-25 19:10 | Pxtn_noise-buffered_10000 | 18.94 | 37.9 |  | 10k buffered .LowJitterPLL_env |

## Summary (2k ref cycles unless noted, Pxtn top, M=5, MASH-1)

| Config | Baseline | Optimized CPython 3.15 | PyPy 3.11 |
|---|---|---|---|
| noise OFF | 5.46 s | 2.58 s (2.1x) | 2.06 s |
| noise ON, legacy RNG (bit-exact golden) | 12.31 s | 6.10 s (2.0x) | 25.65 s (scalar numpy is slow on PyPy) |
| noise ON, buffered RNG (production) | 12.31 s | 3.51 s (3.5x) | - |
| noise ON, buffered RNG, 10k cycles | ~61 s (est.) | 18.94 s | 14.53 s (1.3x vs CPython -> not adopted) |
| 2026-11-26 09:16 | Pxtn_clean_2000 | 2.56 | 25.6 |  |  |
| 2026-11-26 09:29 | Pxtn_clean_2000 | 3.24 | 32.4 | MATCH | seed refactor, manual seeds |
| 2026-11-26 09:29 | Pxtn_noise_2000 | 8.34 | 83.5 | MATCH | seed refactor, manual seeds |
| 2026-11-26 09:29 | sPxtn_clean_2000 | 3.54 | 35.4 | MATCH | seed refactor, manual seeds |
| 2026-11-26 09:30 | sPxtn_noise_2000 | 8.42 | 84.3 | MATCH | seed refactor, manual seeds |
| 2026-11-26 09:38 | sPxtn_clean_2000 | 3.29 | 32.9 | MATCH | after top-script refactor |
| 2026-11-26 09:39 | sPxtn_noise_2000 | 8.56 | 85.6 | MATCH | after top-script refactor |

### Seeds + top-level scripts (2026-11-26, same machine, back to back, Pxtn 10k ref cycles)
| run | wall [s] |
|---|---|
| original script (c21d3bd), noise off, VCD trace on (as shipped) | 50.9 |
| original script (c21d3bd), noise off, trace off | 39.1 |
| unoptimised + crash fix (f67cb15), noise ON, legacy RNG | 78.6 |
| new `mpfb_model_cppll_Pxtn.py --no-noise` (CSV identical to original) | 16.1 (2.4x) |
| new `mpfb_model_cppll_Pxtn.py` default: noise ON, buffered RNG, derived seeds | 27.0 (2.9x) |

Derived seeds, 3 realisations: RMS jitter 226 +- 12 fs (manual seeds: 225 +- 20 fs buffered, 214 +- 33 fs legacy);
band L(f) within the seed spread. Derived mode: 0 duplicate seeds for M=4..12 (manual seeds: 17-70 duplicates).
