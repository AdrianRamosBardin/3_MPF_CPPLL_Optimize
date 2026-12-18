# Examples

All examples are in `examples/` and run from the repository root. They share `examples/pll_tb.py`, which provides:

| Helper | Purpose |
|---|---|
| `make_cfg(overrides)` | `config(parameters(BASE + overrides))`. `BASE` pins the settings the examples rely on (noise switches, no mismatch, derived seeds) |
| `simulate(top, cfg, cycles, mash_enable_s=2.5e-6, probes=None)` | REF clock → `top(cfg, i_ref, o_vco, i_mash_en)` → driver; returns the VCO rising-edge times (np.int64, as). `mash_enable_s=None`: the MASH is never enabled (integer mode) |
| `phase_noise`, `band_level`, `integrated_jitter`, `mean_frequency`, `timing_error`, `summary` | analysis of the edge times |

Each example is also imported by the tests (`tests/test_systems.py`), so they stay working.

| # | File | What it shows |
|---|---|---|
| 1 | `integer_pll.py` | classic integer-N CP-PLL, lock and relock after a ratio step |
| 2 | `fractional_pll.py` | fractional-N with a MASH-1/2/3 divider, no MPFB |
| 3 | `mpfb_pll.py` | the project's MPFB PLL (Pxtn top), fractional and integer mode |
| 4 | `blocks.py` | single blocks driven by ideal clocks: noise source, jitter delay, divider, MASH |
| 5 | `mpfb_ff_noise.py` | combined blocks: how MPFB flip-flop noise reaches the output (study in short) |

---

## Example 1: integer-N PLL

```mermaid
flowchart LR
    REF[ref_model] --> PFD[PFD_model<br/>ID 0]
    PFD -->|UP/DWN| CP[CP_model<br/>Icp]
    CP -->|I| LF[loop_filter_model_exact_dynamic<br/>Rz-Cz ‖ Cp]
    LF -->|Vctrl| VCO[vco_model]
    VCO -->|out| DIV[lo_divider_ideal ÷N]
    DIV -->|FB| PFD
```

The whole top level (`examples/integer_pll.py`):

```python
@block
def _integer_pll(cfg, i_ref, o_vco, n_step):
    p = cfg.param
    up, dn = Signal(bool(0)), Signal(bool(0))
    i_cp, v_ctrl = Signal(0.0), Signal(0.0)
    vco_n = Signal(bool(0))
    div_p, div_n = Signal(bool(0)), Signal(bool(0))
    n_div = Signal(int(p.Divide_N))

    pfd = PFD_model(cfg=cfg, noiseEN=p.noise_on("PFD"), ID=0, i_ref=i_ref, i_clk_feedback=div_p, o_up=up, o_dwn=dn)
    cp  = CP_model(cfg=cfg, noiseEn=p.noise_on("CP"), ID=0, i_updt=o_vco, i_up=up, i_dwn=dn,
                   i_nomCurr=p.Icp, o_current=i_cp)
    flt = loop_filter_model_exact_dynamic(cfg=cfg, noiseEn=p.noise_on("FLT"), i_updt=o_vco,
                                          i_current_input=i_cp, o_voltage_output=v_ctrl)
    vco = vco_model(cfg=cfg, noiseEn=p.noise_on("VCO"), i_Vctrl=v_ctrl, o_lop=o_vco, o_lon=vco_n)
    div = lo_divider_ideal(cfg=cfg, i_div=n_div, noiseEn=False, i_LOP=o_vco, i_LON=vco_n,
                           o_LOP_PD=div_p, o_LON_PD=div_n)
    ...                                   # optional ratio step (see n_step)
    return instances()
```

Settings: `Divide_N = 50` (integer), `multpfb_order = 1` (one PFD/CP pair carrying all of Icp).

```bash
python examples/integer_pll.py                     # noiseless: N exact, L(f) at the numerical floor
python examples/integer_pll.py --cycles 6000 --noise
python examples/integer_pll.py --step 51           # N: 50 -> 51 at 4 us
```

| Run | Result |
|---|---|
| noiseless, 3 000 cycles | N = 50.000000000, in-band L = −340 dBc/Hz (floor) |
| all noise, 6 000 cycles | in-band −115.2 dBc/Hz, jitter (10 kHz–100 MHz) 52.8 fs |
| ratio step 50 → 51 at 4 µs | f_vco 12.500000 GHz → 12.749996 GHz at 5 µs → 12.750000 GHz from 8 µs |

The PLL starts locked because the VCO centre frequency is `REF_freq · Divide_N`. The ratio step is the
way to look at lock acquisition.

## Example 2: fractional-N PLL (MASH, no MPFB)

```mermaid
flowchart LR
    REF[ref_model] --> PFD[PFD_model]
    PFD --> CP[CP_model]
    CP --> LF[loop filter]
    LF --> VCO[vco_model]
    VCO --> DIV[lo_divider_ideal]
    DIV -->|FB| PFD
    DIV -->|clk| MASH[mash_modulator<br/>order k]
    MASH -->|"N = Nint + y[n]"| DIV
```

The same loop as Example 1, plus:

```python
mash = mash_modulator(cfg=cfg, i_clk=div_p, i_rst=False, i_ce=i_mash_en, i_alpha=alpha,
                      o_valid=mash_valid, o_y=mash_y)

@always_comb
def ratio():
    n_div.next = n_int + mash_y          # n_int = floor(Divide_N)
```

```bash
python examples/fractional_pll.py --sdm 1          # Divide_N = 50 + 2^-7 by default
python examples/fractional_pll.py --sdm 3 --frac 0.3
```

Noiseless, 8 000 cycles, `Divide_N = 50 + 2⁻⁷` (the only "noise" is MASH quantization):

| MASH | in-band L 0.2–1 MHz | jitter 10 kHz–100 MHz |
|---|---|---|
| 1 | −104.1 dBc/Hz | 24 ps (fractional spur at f_ref·α = 1.95 MHz, inside the loop bandwidth) |
| 2 | −103.3 dBc/Hz | 549 fs |
| 3 | −136.6 dBc/Hz | 167 fs |

The average ratio is exact. Over 4 096 reference cycles the VCO edge count equals 4096·(50 + 2⁻⁷)
within ±2ᵏ edges (`test_fractional_pll_average_ratio_is_exact`).

## Example 3: MPFB PLL (the project top)

```bash
python examples/mpfb_pll.py --sdm 1 --m 5          # fractional, MPFB with 5 paths
python examples/mpfb_pll.py --integer              # integer mode: MASH and accumulator off
```

`examples/mpfb_pll.py` wraps `mpfb_model_cppll_Pxtn.cppll_top` (see the
[signal flow](architecture.md#3-signal-flow-of-the-mpfb-pll-pxtn-top)). Same ratio as Example 2, noiseless, 8 000 cycles:

| MASH | plain fractional-N (Ex. 2) | MPFB, M = 5 |
|---|---|---|
| 1 | −104.1 dBc/Hz, 24 ps | **−189.1 dBc/Hz, 17 fs** |
| 2 | −103.3 dBc/Hz, 549 fs | −105.0 dBc/Hz, 469 fs |
| 3 | −136.6 dBc/Hz, 167 fs | −99.4 dBc/Hz, 638 fs |

With MASH-1 the MPFB removes the quantization error almost completely. With MASH-2/3 the Pxtn top
cancels little. One reason is the accumulator's saturation for negative errors; another is the MASH-3
overflow risk (see [known issues](models.md#known-issues-summary)). The sPxtn tops (V2 selector, V4
accumulator) are the variant meant for higher orders. Integer mode gives N = 50.000000000 and
L ≈ −330 dBc/Hz (floor).

## Example 4: single blocks

```bash
python examples/blocks.py            # output abridged below
```

```
noise source (buffered): white var 0.997, uniform in [-1, 1], pink slope -11.6 dB/dec
jitter_delay noise=False: mean 20.0000 ps (prop 20.0 ps), std 0.00 fs (expected 0.00 fs)
jitter_delay noise=True:  mean 19.9998 ps (prop 20.0 ps), std 25.35 fs (expected 25.31 fs)
divider: periods [50.0, 51.0] (50 then 51 input periods)
MASH-1: alphabet [0, 1], mean 0.007782 (alpha 0.007812)
MASH-2: alphabet [-1, 0, 1], mean 0.007813 (alpha 0.007812)
MASH-3: alphabet [-3, ..., 3], mean 0.007844 (alpha 0.007812)
```

Each function (`noise_source`, `jitter_delay`, `divider`, `mash`) is a small, self-contained test bench:
an `ideal_clock` drives the block, and a recorder collects the output. Use them as templates for
exploring a block on its own. The model test benches in `tests/models/` go further (PFD, CP,
loop filters, VCO, REF, selector, accumulator).

## Example 5: combined blocks, MPFB flip-flop noise

```bash
python examples/mpfb_ff_noise.py --cycles 10000 --m 5        # ~45 s
```

```
M = 5, 10000 ref cycles, RMS jitter 100 kHz - 100 MHz:
  all output FFs, independent :    2.51 fs
  all output FFs, one seed    :    3.93 fs
  independent - correlated    :    -3.91 dB   (theory -4.74 dB)
  FF0 only: share  74.9 %       (theory 74.4 %)
  PFDs only - FFs only        :    +7.56 dB   (theory +8.0 dB)
```

It runs the MPFB PLL in integer mode with only some blocks noisy. It chooses which flip-flops (or PFDs)
are noisy by temporarily wrapping the model constructors, without editing any model:

```python
with noisy_paths(out_ff=[0]):                 # only output FF 0 noisy (restored on exit)
    stamps, _ = simulate(mpfb_top, cfg, cycles, mash_enable_s=None)
```

The result: path i's jitter counts with the weight of its CP branch, $w_i = I_i/I_{cp}$, so the output noise
scales with $\sum w_i^2 = \tfrac13 + \tfrac23 4^{-(M-1)}$. The full derivation and the 85-case study are in
[studies/mpfb_ff_noise.md](studies/mpfb_ff_noise.md). The comparison uses integrated jitter because
a narrow in-band average needs much longer runs to settle.

---

## Building your own top

1. Write a `@block` with the signature `top(cfg, i_ref, o_vco, i_mash_en)`, wiring models with
   `Signal`s (copy Example 1).
2. Pass each block its noise switch: `noiseEn=cfg.param.noise_on("VCO")`, etc.
3. Run it:

```python
from pll_tb import make_cfg, simulate, summary
cfg = make_cfg({"Divide_N": 40.0, "noiseEn_ALL": True})
stamps, _ = simulate(my_top, cfg, cycles=5000, mash_enable_s=None)
print(summary(stamps, cfg))
```

4. To record more signals, pass probes. A probe is a `@block` that appends to the list it is given:

```python
@block
def ref_probe(cfg, clk, vco, out):
    @always(clk.posedge)
    def r():
        out.append(now())
    return r

stamps, extra = simulate(my_top, cfg, 5000, probes={"ref": ref_probe})
extra["ref"]                                   # reference edge times
```

5. Add a test (see [testing.md](testing.md)), at least lock plus a golden file, so later changes can't
   silently break it.
