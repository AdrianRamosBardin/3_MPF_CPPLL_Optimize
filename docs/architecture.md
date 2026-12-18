# Architecture

## 1. Event-driven simulation in attoseconds

The simulator uses the myhdl kernel as a **discrete-event simulator**. There is no fixed time step:
time jumps from one event (a clock edge, a current change) to the next. The time unit is one
attosecond:

```python
param.TIME_UNIT = 1e18          # simulator ticks per second -> 1 tick = 1 as
delay(int(20e-12 * param.TIME_UNIT))   # wait 20 ps
now() / param.TIME_UNIT         # current time in seconds
```

With 1 as resolution, a 12.5 GHz VCO period (80 ps) is 80 000 000 ticks. Jitter of a few
femtoseconds is resolved, and edge timing is exact integer arithmetic.

Consequences you should know:

* Every edge costs work, and the run time scales with the number of events (about 20 per VCO edge
  in the MPFB PLL). Faster PLLs or longer runs take proportionally longer; see [performance.md](performance.md).
* **Resolution limit.** The VCO model truncates each half period to whole attoseconds and does not carry
  the remainder over. Period changes smaller than 1 as are lost. That is a relative frequency step of
  1.25·10⁻⁸ (about 150 Hz at 12.5 GHz), so effects below about −175 dBc/Hz in-band disappear. A
  noiseless PLL shows L(f) ≈ −275…−340 dBc/Hz, the numerical floor.

## 2. Blocks, signals and the configuration object

Every model is a myhdl `@block` function. It takes:

* `cfg`: the configuration object (`config(parameters(...))`). `cfg.param` holds every parameter.
* `noiseEn` / `noiseEN`: whether this block's noise sources are active.
* input and output `Signal`s: `bool` for clocks and logic, `float` for currents and voltages,
  `int`/`intbv` for digital words.

Inside, behaviour is written as generators (`@always(clk.posedge)`, `@instance`, `@always_comb`).
A top level connects the blocks with signals and returns `instances()`.

```python
@block
def my_pll(cfg, i_ref, o_vco, i_mash_en):
    p = cfg.param
    up, dn, i_cp, v_ctrl = Signal(bool(0)), Signal(bool(0)), Signal(0.0), Signal(0.0)
    ...
    pfd = PFD_model(cfg=cfg, noiseEN=p.noise_on("PFD"), ID=0, i_ref=i_ref, i_clk_feedback=div_p, o_up=up, o_dwn=dn)
    cp  = CP_model(cfg=cfg, noiseEn=p.noise_on("CP"), ID=0, i_updt=o_vco, i_up=up, i_dwn=dn, i_nomCurr=p.Icp, o_current=i_cp)
    ...
    return instances()
```

Two myhdl rules that matter when you write blocks:

* **Delta cycles.** Assigning `sig.next = v` takes effect at the end of the current delta cycle. A
  process reading `sig` in the same activation still sees the old value.
* **Every sub-block of a block must come from a `@block` function.** That includes probes and
  wrappers, otherwise myhdl raises `BlockError: subblock … should be encapsulated in a block decorator`.

## 3. Signal flow of the MPFB PLL (Pxtn top)

```mermaid
flowchart LR
    REF[REF clock<br/>ref_model] --> PFD0[PFD 0] & PFD1[PFD 1] & PFDM[PFD M-1]
    PFD0 --> CP0[CP 0 · Icp/2]
    PFD1 --> CP1[CP 1 · Icp/4]
    PFDM --> CPM[CP M-1 · Icp/2^M-1]
    CP0 & CP1 & CPM --> SUM((Σ I))
    SUM --> LF[sampled loop filter<br/>Rz Cz Cp Cs]
    LF --> VCO[VCO]
    VCO --> DIV[÷N divider]
    DIV --> RET[retimer FFs<br/>VCO-clocked]
    RET --> MUX[path muxes<br/>pSel, xtend]
    MUX --> FF0[out FF 0] & FF1[out FF 1] & FFM[out FF M-1]
    FF0 --> PFD0
    FF1 --> PFD1
    FFM --> PFDM
    DIV --> MASH[MASH ΔΣ]
    MASH -->|y| DIV
    MASH --> ACC[MPFB accumulator]
    ACC -->|pSel, xtend| MUX
```

1. The **MASH** dithers the divide ratio `N[n] = floor(Divide_N) + y[n]`, so the average equals
   `Divide_N`. The cost is a quantization error in the feedback timing.
2. The **accumulator** follows that error and, each reference cycle, selects paths (`pSel`) whose
   feedback edge is taken 1, 2 or 4 VCO periods later (`xtend`).
3. Path *i* drives a CP branch with current Icp·2^−(i+1). The extra charge therefore forms a
   binary-weighted DAC that cancels the quantization error before it reaches the loop filter.
4. The **sampled loop filter** integrates the CP current on Cs while the switch is open (REF low). It
   shares the charge with Cp/Cz when the switch closes (REF high).

In **integer mode** (integer `Divide_N`, MASH never enabled) the accumulator never runs. `pSel` and
`xtend` stay 0, and all M paths carry the same edge. This isolates the noise of the blocks from the
quantization noise; see the [study](studies/mpfb_ff_noise.md).

## 4. How noise is modelled

| Where | Mechanism | Model |
|---|---|---|
| REF, VCO | **period jitter**: each period is `T + σ₂·white + σ₃·pink`. Its integral gives 1/f² and 1/f³ phase noise | `ref_model`, `vco_model` |
| REF, VCO, PFD, divider, MPFB flip-flops | **edge jitter**: each edge is delayed by `prop_delay + σ·white + σ_p·pink`, giving a flat phase-noise floor | `jitter_delay_driver` |
| CP | **current noise** added while a branch conducts, refreshed every VCO edge (thermal 4kTγ·gm + flicker) | `CP_model` |
| Loop filter | **voltage noise** of Rz (4kTR), low-pass filtered, added to the control voltage | `loop_filter_model_*` |

All random numbers come from `common/helpers/noise.py`:

* `noise_buffered` (default) draws 64 k samples at a time with numpy. It is 5–8× faster than drawing one value per call.
* `noise_legacy` reproduces the original scalar `RandomState` stream bit-exactly, which the bench goldens use.

Every noise source has its own **seed**, derived from a master seed and the source's name, and the
simulator checks that no two sources share one. See [configuration.md](configuration.md#seeds).

## 5. Outputs

Simulations record the **VCO rising-edge times** (integer attoseconds). Everything else (frequency,
phase error, L(f), jitter, spurs) is computed from those timestamps afterwards:

```
timing error   x[k] = t[k] − (a·k + b)                    (linear fit removes frequency and phase)
phase          φ[k] = 2π f₀ x[k]
L(f)           = S_φ(f) / 2                             (Welch, one-sided S_φ)
RMS jitter     = sqrt(2 ∫ L(f) df) / (2π f₀)
```

`common/helpers/run_top.py` writes `<name>.csv` and a `<name>.json` metadata file per run. The
examples return numpy arrays directly. Helpers: `examples/pll_tb.py` (`phase_noise`, `band_level`,
`integrated_jitter`, `mean_frequency`).
