# MPF-CPPLL: event-driven charge-pump PLL simulator

Attosecond-resolution, event-driven simulation of charge-pump PLLs in Python with
[myhdl](https://github.com/imec-myhdl/myhdl) (IMEC fork). The main design is a fractional-N PLL with
**multipath feedback (MPFB)**. The MPFB cancels the ΔΣ quantization error with binary-weighted
charge-pump paths. The model library also builds plain integer-N and fractional-N PLLs.

```bash
python -m pip install -r requirements-dev.txt
python examples/integer_pll.py --noise          # integer-N PLL
python examples/mpfb_pll.py --sdm 1             # MPFB fractional-N PLL
python -m pytest -n auto                        # test suite
```

**Documentation: [docs/](docs/README.md)**
([getting started](docs/getting-started.md) · [architecture](docs/architecture.md) ·
[models](docs/models.md) · [configuration](docs/configuration.md) · [examples](docs/examples.md) ·
[running](docs/running.md) · [testing & CI](docs/testing.md) · [performance](docs/performance.md) ·
[MPFB flip-flop noise study](docs/studies/mpfb_ff_noise.md))
