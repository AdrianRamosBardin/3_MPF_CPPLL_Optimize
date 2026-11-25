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
