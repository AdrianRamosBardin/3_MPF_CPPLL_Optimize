# Getting started

## 1. Install

Python 3.12 or newer (developed and tested with 3.15). The simulator needs the **IMEC fork of
myhdl**, pinned in `requirements.txt`.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt      # runtime + pytest
```

> **Use `python -m pip`, not `pip`.** The existing `.LowJitterPLL_env` was copied from another project
> and its `bin/pip` script still points to that project's interpreter
> (`LowJitter_PLL_python-main/.LowJitterPLL_env`). `pip install …` would install into the other
> environment. `python -m pip` always uses the interpreter you call.

Check the installation:

```bash
python -m pytest -n auto          # all fast tests should pass (2 are expected failures, see testing.md)
```

## 2. First simulation

```bash
python examples/integer_pll.py --cycles 6000 --noise
```

```
VCO edges          : 299950
mean frequency     : 12.500000043 GHz  (N = 50.000000174, target 50.000000000)
in-band L 0.2-1MHz : -115.2 dBc/Hz
jitter 10k-100M    : 52.8 fs
```

The example builds a 250 MHz → 12.5 GHz integer-N CP-PLL from the model library and simulates
6 000 reference cycles. It prints the measured frequency, the in-band phase noise and the integrated
jitter. See [examples.md](examples.md) for the other examples.

## 3. The project's MPFB PLL

The project tops live in `multipath_model_cppll/`. Run them from that directory (they use
`from models...` imports):

```bash
cd multipath_model_cppll
python mpfb_model_cppll_Pxtn.py --cycles 20000              # noise on (default), MASH from parameters.py
python mpfb_model_cppll_Pxtn.py --no-noise --set multpfb_order=6 SDM_order=1
python mpfb_model_cppll_Pxtn.py --seed 3 --name run_seed3   # another noise realisation
python mpfb_model_cppll_Pxtn.py --help
```

Each run writes `<name>.csv` (VCO rising-edge times in attoseconds, one per line) and `<name>.json`
(settings, all seeds, wall time, git commit). Plot the phase noise with the scripts in
`plot_dBcpHz_read_CSV/` (see [running.md](running.md#analysis)).

## 4. Next steps

* [Architecture](architecture.md): how the simulator is put together
* [Configuration](configuration.md): parameters, noise switches, seeds
* [Testing](testing.md): keep the models correct while you change them
