# MPF-CPPLL simulator: documentation

An event-driven, attosecond-resolution simulator of charge-pump PLLs written with
[myhdl](https://github.com/imec-myhdl/myhdl) (IMEC fork). The main design is a fractional-N CP-PLL
with **multipath feedback (MPFB)**. The MPFB cancels the ΔΣ quantization error with binary-weighted
charge-pump paths. The same block library also builds plain integer-N and fractional-N PLLs.

| Document | What it covers |
|---|---|
| [Getting started](getting-started.md) | Install, run a first simulation, read the result |
| [Architecture](architecture.md) | How the simulator works: time base, signal flow, blocks, noise, outputs |
| [Model reference](models.md) | Every model: ports, parameters, behaviour, noise formula, known issues, test bench |
| [Configuration](configuration.md) | `parameters.py`, overrides, noise switches, seeds, noise generator |
| [Examples](examples.md) | Integer-N, fractional-N, MPFB PLLs, single blocks, combined-block study, building your own top |
| [Running simulations](running.md) | Top-level scripts, sweeps, multisource jitter budget, output files, analysis |
| [Testing and CI](testing.md) | Test layout, running tests, golden files, writing a test bench, GitHub Actions |
| [Performance](performance.md) | Where the time goes, what was optimized, benchmarks |
| [Study: MPFB flip-flop noise](studies/mpfb_ff_noise.md) | Why output-FF and PFD noise scale with Σwᵢ², with simulations |

## Repository layout

```
multipath_model_cppll/        the simulator
  config/parameters.py        all parameters (+ derived values)
  config/config.py            config(parameters) object passed to every block
  models/                     block models (REF, PFD, CP, loop filters, VCO, divider, MASH, MPFB, delay cell)
  common/helpers/             noise generators, seeds, run_top test bench, driver
  mpfb_model_cppll_*.py       top levels (Pxtn, sPxtn, sweep variants)
  paramSweep.py               parallel parameter sweeps
  multiSource_Sweep.py        jitter contribution of each noise source
examples/                     self-contained example PLLs and block demos (documented in examples.md)
tests/                        pytest suite: tests/models/ = one test bench per model
bench/                        speed benchmark + bit-exact golden references of the original code
studies/                      analysis studies (scripts + results)
plot_dBcpHz_read_CSV/         stand-alone analysis / plotting scripts
docs/                         this documentation
```

## Thirty-second tour

```bash
python examples/integer_pll.py --noise            # integer-N PLL, all noise sources on
python examples/fractional_pll.py --sdm 1         # fractional-N without MPFB: 24 ps of jitter
python examples/mpfb_pll.py --sdm 1               # same ratio with MPFB (M = 5): 17 fs
python -m pytest -n auto                          # 115 tests, ~30 s on a 20-core machine
```
