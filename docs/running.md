# Running simulations

Run the project tops and sweeps from `multipath_model_cppll/`. Their imports are relative to that
directory (`from models...`), and outputs are written to the current directory.

## Top-level scripts

| Script | Top | Notes |
|---|---|---|
| `mpfb_model_cppll_Pxtn.py` | pulse-extension MPFB (`multipath_feedback` V1 + `multpfb_accumulator_fxp`) | also has a CP current / Q-error monitor (`curr_monitor`) |
| `mpfb_model_cppll_sPxtn.py` | smart pulse extension (`multipath_feedback_V2` + `multpfb_accumulator_V4_fxp`) | M = 4…8 only; prints MASH / Q-noise averages |
| `mpfb_model_cppll_sweep_Pxtn.py`, `..._sweep_sPxtn.py` | the same tops with a `runSim()` entry point for sweeps | the sweep sPxtn top drives `w_lut_sel` from `random` (experimental; unseeded, so runs are not reproducible) |

Each `__main__` has a settings block (`SIMULATION_CYCLES`, `NOISE_ON`, `TRACE_VCD`, `NOISE_SEED`,
`OVERRIDES`, `file_name`) that you can also override on the command line:

```bash
python mpfb_model_cppll_Pxtn.py --help
python mpfb_model_cppll_Pxtn.py --cycles 50000                      # defaults: noise on, no VCD
python mpfb_model_cppll_Pxtn.py --no-noise --trace                  # waveform in mpfb_cppll.vcd (slow, large)
python mpfb_model_cppll_Pxtn.py --seed 7 --set multpfb_order=6 SDM_order=2 --name m6_sdm2_s7
```

`--set` takes Python literals (`KEY=VAL`); a value that isn't a literal is passed as a string.

## `run_top`: the shared runner

`common/helpers/run_top.py` builds the test bench (REF clock → top → driver), runs it and writes the outputs:

```python
from common.helpers.run_top import run_top
stamps, meta = run_top(cppll_top, overrides={"noiseEn_ALL": True}, cycles=20000,
                       file_name="run1", trace=False, cfg=None, mash_enable_s=2.5e-6, out_dir=".")
```

| Output | Content |
|---|---|
| `<name>.csv` | VCO rising-edge times in attoseconds, one per line (same format as the old `write_data_to_file_am`) |
| `<name>.json` | top, cycles, overrides, noise switches per block, noise generator, seed mode and masters, **every seed**, f_ref, N, M, SDM order, VCO edges, wall time, git commit, Python version, date |
| `<name>.vcd` | only with `trace=True` |

`mash_enable_s` is when the MASH gets enabled. A value larger than the simulated time (e.g. `1.0`)
gives integer mode.

## Parameter sweeps: `paramSweep.py`

```python
TOP = "mpfb_model_cppll_sweep_sPxtn"
sweeps = {"multpfb_order": [4, 5, 6, 7, 8], "SDM_order": [1, 2, 3]}     # every combination
```

```bash
python paramSweep.py                       # all cores, settings from the file
python paramSweep.py --cycles 20000 --workers 8 --no-noise
```

* Runs the points in parallel with `ProcessPoolExecutor` (one worker per core by default).
* A failing point is reported and the others continue.
* Each point writes `<prefix>_<key>-<value>….csv/.json`; `sweep_summary.json` lists all points, wall
  times and errors.
* Monte-Carlo: sweep the seed, e.g. `sweeps = {"noise_seed_master": list(range(8))}`. At 10 k cycles
  the RMS jitter varies by about ±15 % between seeds, so compare averages of several seeds.

## Jitter budget per noise source: `multiSource_Sweep.py`

One simulation per source (`NONE, REF, VCO, CP, FLT, PFD, MPFB, FULL`), each with only that source on.
The default is **integer mode**: integer `Divide_N`, MASH never enabled, so there is no quantization
noise.

```bash
python multiSource_Sweep.py                                    # Pxtn, 50k cycles, seed 0
python multiSource_Sweep.py --cycles 20000 --seeds 0 1 2       # Monte-Carlo average
python multiSource_Sweep.py --sources REF VCO FULL --mode fractional
```

It prints a table of RMS jitter (10 kHz–100 MHz), each source's share of the power, band levels, and
the quadrature sum of the single sources, which should match `FULL`. The table is also saved as
`msrc_summary.json`. Example (3 000 cycles, a smoke test only):

| source | jitter [fs] | share |
|---|---|---|
| NONE | 0.0 | |
| REF | 14.6 | 0.6 % |
| VCO | 19.9 | 1.1 % |
| CP | 187.1 | 98.1 % |
| FLT | 4.3 | 0.1 % |
| PFD | 5.7 | 0.1 % |
| MPFB | 2.3 | 0.0 % |
| FULL | 185.8 | (RSS of singles 188.9) |

The CP dominance comes largely from the [CP flicker-noise issue](models.md#known-issues-summary).

## Analysis

Phase noise and jitter are computed from the edge timestamps
(see [architecture.md](architecture.md#5-outputs)).

* `plot_dBcpHz_read_CSV/plot_dBcpHz_read_CSV.py -f run1.csv -s 10e-6`: L(f), time-domain and
  spur plots (`-n` no plot, `-p` save without showing, `-np NAME` file name for saved plots).
* `bench/compare_pn.py a.npy b.npy`: f₀, RMS jitter and band levels of two runs side by side.
* In Python: `examples/pll_tb.py` → `phase_noise(stamps)`, `band_level(f, L, lo, hi)`,
  `integrated_jitter(f, L, f0, lo, hi)`.

## Benchmark and bit-exact references: `bench/`

```bash
python bench/bench_sim.py --top Pxtn --cycles 2000 --noise --check       # compare with bench/golden
python bench/bench_sim.py --top Pxtn --cycles 2000 --profile             # cProfile top 25
python bench/bench_sim.py --top Pxtn --cycles 10000 --noise --noise-impl buffered --seed-mode derived
```

The goldens were recorded on the original code (legacy noise generator, manual seeds). Every run is
logged in `bench/results.md`.
