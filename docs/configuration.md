# Configuration

All parameters live in `multipath_model_cppll/config/parameters.py`. A simulation gets them through a
`config` object:

```python
from config.parameters import parameters
from config.config import config

cfg = config(parameters(overrides={"multpfb_order": 6, "SDM_order": 2, "noiseEn_ALL": True}))
cfg.param.Icp, cfg.param.VCO_center_freq        # derived values are ready to use
```

## How parameters are built

1. `_set_defaults()` sets every base parameter.
2. `overrides` replace base parameters. An unknown name raises `ValueError` (tested), so typos fail loudly.
3. `_recompute()` derives everything else: frequencies, loop-filter components, CP current,
   mismatch samples, noise scales and seeds.

Override **base** parameters only. Derived values (`Icp`, `Rz`, `Cp`, `VCO_center_freq`, …) are
recomputed and would overwrite your value. The [design equations](models.md#loop-filters) show which
base parameter drives which derived value.

> The tests and examples never rely on the defaults in `parameters.py`. They pass every setting
> that matters explicitly (`BASE` in `tests/conftest.py` and `examples/pll_tb.py`), so you can edit
> the defaults while experimenting without breaking the test suite.

## Main parameters

| Group | Parameter | Meaning |
|---|---|---|
| Loop | `REF_freq` | reference frequency [Hz] |
| | `Divide_N` | divide ratio. A fractional part makes the PLL fractional-N (MASH input) |
| | `PLL_Bw_Hz`, `phi_m_deg` | loop bandwidth target and phase margin → Rz, Cp, Cs, Icp |
| | `Cz` | integrating capacitor; scales the filter impedance level |
| | `kVCO` | VCO gain [Hz/V] |
| ΔΣ | `SDM_order` | MASH order 1–3 (also sets the number of MPFB retimer stages: 2/3/5) |
| | `frac_width` | MASH accumulator width |
| | `dither_enable`, `ditherShapping`, `dither_seed`, `HK_a` | MASH dither and HK-MASH options |
| MPFB | `multpfb_order` | number of feedback paths M (the CP is split into M binary-weighted branches) |
| | `retim_FF_avg_dly`, `retim_sigma_rel` | retimer FF delay and its relative mismatch |
| | `output_FF_avg_dly`, `output_FF_sigma_rel` | output FF delay and its relative mismatch |
| | `dem_mode`, `lfsr_*`, `requantizer_order`, `enRequantizer` | V4 accumulator options (sPxtn) |
| CP | `gmId`, `gamma`, `TEMP_K` | thermal-noise model of the CP |
| | `CP_missmatch_avg`, `CP_InternalMismatch_sigma_rel` | UP/DWN current mismatch (mean, spread over paths) |
| | `CP_sigma_rel` | unit-current-source mismatch → branch currents |
| | `tau_avg`, `DeadTime_sigma_rel` | CP dead time |
| PFD | `PFD_prop_delay`, `rstDelay` | UP/DWN delay and reset delay |
| Noise levels | `REF_noise_floor`, `REF_BUFF_noise_floor`, `REF_1F2_crossover`, `REF_1F3_crossover` | reference noise profile |
| | `VCO_noise_floor`, `VCO_1F2_crossover`, `VCO_1F3_crossover` | VCO noise profile |
| | `dBcpHzf0_PFD`, `PFD_fcross` | PFD floor (at `REF_freq`) and 1/f corner |
| | `retim_noise_floor`, `output_FF_noise_floor`, `*_cross_freq` | MPFB flip-flop floors (at the VCO frequency) |
| | `dBcpHzf0_DIV`, `DIV_fcross` | divider (only `lo_divider_jitter`) |
| Simulation | `TIME_UNIT` | 1e18 (attoseconds). Do not change |
| | `pinkNrows` | rows of the pink-noise generator |
| | `debug_monitors` | drive VCD-only monitor signals (slower) |

## Noise switches

A block is noisy only if the master switch **and** its own switch are on:

```python
param.noise_on("CP")  ==  noiseEn_ALL and noiseEn_CP
```

| Switch | Blocks |
|---|---|
| `noiseEn_ALL` | master switch |
| `noiseEn_REF`, `noiseEn_VCO`, `noiseEn_CP`, `noiseEn_FLT`, `noiseEn_PFD` | the named block |
| `noiseEn_DIV` | divider (no effect with `lo_divider_ideal`, which has no noise) |
| `noiseEn_MPFB` | MPFB retimer **and** output flip-flops (Pxtn). `outputFF_noiseEn` / `retimerFF_noiseEn` only act in the V2 selector (sPxtn) |

Inside a block, extra enables refine this further (`REF_EnNoiseFloor`, `REF_BUFF_EnNoiseFloor`,
`VCO_EnNoiseFloor`).

## Noise generator

`noise_impl = "buffered"` (default, fast) or `"legacy"` (the original scalar stream, needed to
reproduce the bench goldens bit-exactly). Both are statistically equivalent: PSD level within
0.03 dB, and PLL jitter within the seed spread (`bench/validate_noise.py`).

## Seeds

Every noise source needs its own seed. Two sources with the same seed produce identical noise, which
is fully correlated rather than independent.

| Setting | Meaning |
|---|---|
| `seed_mode = "derived"` (default) | every noise seed is derived from `noise_seed_master` and the source's name; mismatch samples from `mismatch_seed_master` |
| `seed_mode = "manual"` | the hand-written seeds in `parameters.py` (old behaviour). Several of them collide; used by the bench goldens |
| `noise_seed_master` | change it for another noise realisation (Monte-Carlo) |
| `mismatch_seed_master` | change it for another mismatch sample (FF delays, CP currents, dead time) |
| `noise_seed_offset` | added to every noise seed (older Monte-Carlo knob; prefer the master seed) |

**How seeds are derived** (`common/helpers/seeds.py`):

```python
derive_seed(master, "noise_seed_PFD_UP", 3)       # 63-bit: SHA-256(name) + numpy SeedSequence(master)
param.sub_seed(parent_seed, "dly_up")             # sub-blocks derive from the block that contains them
```

* Every seed field of `parameters` (scalars such as `noise_seed_REF`, and lists such as
  `noise_seed_PFD_UP[i]`, `output_FF_Nseed[i]`) is filled from its own name. Lists are at least
  `max(16, multpfb_order)` long.
* Sub-blocks, for example the three delay cells inside each CP and the reset cell inside each PFD,
  derive their seed from their parent's seed. Seeds are unique through the whole hierarchy.
* Adding a new source never changes the existing seeds, because they depend only on their own names.
* A seed you pass explicitly as an override is kept.

**Collision check.** Every `noise()` call registers its seed. In derived mode a seed used twice raises
`SeedCollisionError`; in manual mode it prints one warning. The registry is reset when a `config` is
created, and before each elaboration in `examples/pll_tb.simulate` and the test runner
(`tests/conftest.run_tb`). If you elaborate twice with the same `cfg` anywhere else, including
`run_top(..., cfg=cfg)` called twice, call `common.helpers.seeds.reset_registry()` first. For a source that deliberately replays another one's
stream, use `noise(seed, replica=True)`.

Verified: 0 duplicate seeds for every top with M = 4…16. The manual seeds had 17–70 duplicates.

## Configs and multiprocessing

`config` is picklable. On unpickling in a worker process (`ProcessPoolExecutor`, `multiprocessing`) it
re-applies the noise generator, seed offset and seed mode, which are stored in environment variables so
that all import paths see them (tested by `test_config_survives_pickling`).
