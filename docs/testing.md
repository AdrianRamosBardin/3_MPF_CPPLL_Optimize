# Testing and continuous integration

The test suite protects existing features against future changes. It has three layers:

| Layer | Where | What it checks |
|---|---|---|
| **Model test benches** | `tests/models/test_*.py` | one self-contained test bench per model: ideal stimulus in, behaviour checked against an analytic expectation |
| **System tests** | `tests/test_systems.py`, `tests/test_infrastructure.py` | full PLLs (lock, exact average ratio, MPFB cancellation, integer mode), noise generators, seeds, parameters, output files |
| **Golden references** | `tests/golden/*.npy`, `bench/golden/*.npy` | bit-exact VCO edge times of short runs: **any** behaviour change shows up |
| **Slow statistics** (`-m slow`) | `tests/test_slow_statistics.py` | physics results: the Σwᵢ² flip-flop noise law, FF0 share, PFD/FF gap, multisource power sum |

## Running the tests

```bash
python -m pytest                       # fast suite (~115 tests). Slow tests are skipped by default
python -m pytest -n auto               # in parallel (pytest-xdist): ~30 s on 20 cores, ~35 s on 4
python -m pytest tests/models/test_pfd.py -v          # one file, verbose
python -m pytest -k "mash and not slow"                # by name
python -m pytest -m slow -n auto --dist loadfile       # slow statistical tests (~3 min on 4+ cores)
python -m pytest -m "slow or not slow"                 # everything
```

A normal result looks like this:

```
115 passed, 2 xfailed in 26.04s
```

The two `xfailed` are **known model issues** that are pinned on purpose
(see [known issues](models.md#known-issues-summary)). They are `strict` expected failures. When
someone fixes the issue, the test starts to pass, pytest reports it as a failure ("XPASS(strict)"),
and that tells you to remove the `xfail` mark. From then on the test guards the fix.

## Model test benches (`tests/models/`)

Each file tests one model and is as self-contained as possible. It builds its own stimulus (ideal
clocks, pulses with chosen widths, current steps) and uses only the model under test, myhdl, numpy and
two small helpers from `tests/conftest.py`: `make_cfg(**overrides)` and `run_tb(tb)`.

| File | Model | Main checks |
|---|---|---|
| `test_pfd.py` | `PFD_model_mpfb` | W_UP − W_DN = Δ for ±Δ; reset width = rstDelay + prop; prop delay; noise σ = 2σ_PFD (4 edges); coincident-edge quirk |
| `test_cp.py` | `CP_model_mpfb` | Q = I_up·W_up − I_dn·W_dn with and without UP/DWN mismatch; zero output when idle; noise only while conducting; *xfail*: flicker follows CP_fcross |
| `test_loop_filter.py` | both loop filters | analytic step response (< 0.5 %), zero input → zero output, linearity; sampled filter linear in injected charge |
| `test_vco_ref.py` | `vco_model`, `ref_model` | f = f_c + K_VCO·V; periodic when noiseless; 1/f² + 1/f³ profile (±1.5 dB); REF frequency and noise floor (±1 dB) |
| `test_jitter_delay.py` | `jitter_delay_driver` | exact delay on both edges; σ = formula (±5 %) at two frequencies; white edge to edge; seeding; `rst_clear` cancels edges in flight; fast == reference implementation |
| `test_divider_mash.py` | `lo_divider_ideal`, `mash_modulator` | ratio N exact for N = 2…128; ratio change at a period boundary; MASH range, exact average, bounded error, noise-shaping order |
| `test_mpfb_selector_accumulator.py` | `multipath_feedback`, `multpfb_accumulator_fxp` | selected paths delayed by 1/2/4 VCO periods, path ↔ pSel bit mapping; accumulator tracks q within one command LSB (MASH-1, MASH-2 for q ≥ 0); *xfail*: MASH-3 overflow |

### Writing a test bench for a new or changed model

Template (`tests/models/test_mymodel.py`):

```python
"""Self-contained test bench: my_model (models/my_model.py).
Expected behaviour: <write the analytic expectation here>"""
import numpy as np
import pytest
from myhdl import Signal, StopSimulation, always, block, delay, instance, instances, now

from conftest import run_tb
from models.my_model import my_model


def run(cfg, stimulus_param):
    T = cfg.param.TIME_UNIT                     # 1e18: times are in attoseconds
    out = []

    @block
    def tb():
        a, b = Signal(bool(0)), Signal(bool(0))

        @instance
        def stim():                              # ideal stimulus written out explicitly
            for _ in range(100):
                yield delay(int(2e-9 * T))
                a.next = not a
            raise StopSimulation                 # ends the simulation

        dut = my_model(cfg=cfg, noiseEn=False, i_in=a, o_out=b)

        @always(b.posedge)                       # recorder
        def rec():
            out.append(now())
        return instances()

    run_tb(tb)                                   # also resets the seed-collision registry
    return np.array(out) / T


def test_behaviour(make_cfg):
    cfg = make_cfg(SOME_PARAMETER=1.0)           # BASE settings + what this test needs
    t = run(cfg, ...)
    assert np.allclose(np.diff(t), 4e-9, atol=2e-18)
```

Tips:

* **Watch the units.** Times in the simulator are attoseconds: 12.5 GHz is a period of 80 000 000 as.
* Sub-blocks of the test bench (probes, wrappers) must be `@block` functions.
* For noisy checks, compare a statistic with its formula and pick a tolerance from the sample size
  (for N samples the relative error of a standard deviation is about 1/√(2N)).
* Run each case in a fresh `cfg` (or rely on `run_tb`, which resets the seed registry).

## Golden files

`golden(name, array)` (a fixture in `conftest.py`) compares an array **bit-exactly** with
`tests/golden/<name>.npy`:

* missing file → it is created and the test is skipped ("rerun to compare");
* mismatch → the test fails and reports the first differing index.

After an **intended** behaviour change (a model fix, new default):

```bash
python -m pytest --regen-golden                         # rewrite tests/golden/*.npy
python bench/bench_sim.py --top Pxtn --cycles 2000 --save-golden            # and the bench references
python bench/bench_sim.py --top Pxtn --cycles 2000 --noise --save-golden
python bench/bench_sim.py --top sPxtn --cycles 2000 --save-golden
python bench/bench_sim.py --top sPxtn --cycles 2000 --noise --save-golden
git add tests/golden bench/golden && git commit -m "Regenerate goldens: <why>"
```

Commit regenerated goldens together with the change that caused them and say why in the commit
message. A golden diff with no explanation is a regression.

The bench goldens (`test_bench_golden_bit_exact`) pin the original settings explicitly: legacy noise
generator, manual seeds, 1.5 % FF mismatch, `Divide_N = 50 + 2⁻⁷`, MASH-1, M = 5. Everything else comes
from `parameters.py`, so changing another default there also changes them.

## Continuous integration on GitHub

GitHub can run the tests automatically through **GitHub Actions**. The workflow is in
`.github/workflows/tests.yml`:

| Job | When | What |
|---|---|---|
| `fast` | every push and every pull request | install `requirements-dev.txt` on Ubuntu with Python 3.15, run `pytest -n auto` (~2 min) |
| `slow` | Mondays 03:00 UTC, or by hand | `pytest -m slow -n auto --dist loadfile` |

To use it:

1. Create a repository on GitHub, add it as a remote and push. The repository currently has no remote:
   ```bash
   git remote add origin git@github.com:<you>/<repo>.git
   git push -u origin master
   ```
2. Open the repository's **Actions** tab. The `tests` workflow runs on that push. Each run shows a
   green check or a red cross per job, with the full pytest log.
3. With pull requests, GitHub shows the result on the PR. Under *Settings → Branches → Branch
   protection* you can require the `fast` job to pass before merging.
4. Run the slow job by hand: *Actions → tests → Run workflow*.
5. Optional badge for the README:
   `![tests](https://github.com/<you>/<repo>/actions/workflows/tests.yml/badge.svg)`

GitHub Actions is free for public repositories and has a monthly free quota for private ones. The fast
job uses about 2 minutes per push.

The workflow installs exactly what `requirements*.txt` lists, including the pinned IMEC myhdl commit.
A fresh environment built from those files passes the suite (115 passed, 2 xfailed), so CI does not
depend on anything installed only on your machine.

## What to run when

| You changed… | Run |
|---|---|
| a model | its test bench in `tests/models/`, then `pytest -n auto` |
| anything performance-related | `pytest -n auto` (goldens must stay bit-exact) and `bench/bench_sim.py` for timing |
| noise models or noise statistics | add `-m slow` |
| defaults in `parameters.py` | `pytest -n auto`; the bench goldens may need regenerating if you changed something they don't pin |
