# Model reference

All models are in `multipath_model_cppll/models/`. Units are SI unless noted, and time inside the
simulator is in attoseconds (`param.TIME_UNIT = 1e18`). Each model has a self-contained test bench
in `tests/models/`, which is the best executable description of its behaviour.

Contents: [Noise source](#noise-source) · [Jitter-delay cell](#jitter-delay-cell) ·
[Reference clock](#reference-clock) · [VCO](#vco) · [PFD](#pfd) · [Charge pump](#charge-pump) ·
[Loop filters](#loop-filters) · [Divider](#divider) · [MASH ΔΣ modulator](#mash-δσ-modulator) ·
[MPFB path selector](#mpfb-path-selector) · [MPFB accumulator](#mpfb-accumulator) ·
[Other and legacy models](#other-and-legacy-models) · [Known issues](#known-issues-summary)

---

## Noise source

`common/helpers/noise.py`. Test bench: `tests/test_infrastructure.py`.

```python
src = noise(seed, pinkNrows=32, replica=False)
src.whiteNoiseGenerator()     # N(0, 1)
src.uniformNoiseGenerator()   # U(-1, 1)
src.pinkNoiseGenerator()      # 1/f noise (stochastic Voss-McCartney, 32 rows); std ≈ 4.1, ~ -10 dB/dec
```

* `noise()` is a factory. It returns `noise_buffered` (default: 64 k samples per numpy call, handed out
  from a Python list) or `noise_legacy` (the original scalar `RandomState` stream, bit-exact with old
  results). Select with `param.noise_impl`.
* Every call registers its seed for the [collision check](configuration.md#seeds).
  `replica=True` marks a source that deliberately replays another one's stream (used by
  `period_delay_drvr`).
* Outputs are Python `float`s. A numpy scalar reaching `Signal` arithmetic made numpy treat the
  Signal as an array, which crashed CP noise runs before.
* The pink output is **not** unit variance: it is the sum of 32 unit rows, std ≈ 4.1. Scale it accordingly.

## Jitter-delay cell

`models/jitter_delay_drvr.py`. Test bench: `tests/models/test_jitter_delay.py`.

```python
jitter_delay_driver(cfg, w_in, o_out, noiseEn, rst_clear, prop_delay_s, input_freq_Hz,
                    noise_floor_dBc, cross_freq_Hz, noise_seed)
```

A **transport delay**. Every edge (rising and falling) of `w_in` appears on `o_out` after

$$ t_d = \max\big(0,\ \tau_{prop} + \sigma_w\, w[k-1] + \sigma_p\, p[k-1]\big) $$

$$ \sigma_w = \frac{1}{2\pi}\sqrt{10^{L_0/10}\, T_{in}}, \qquad \sigma_p = \sigma_w\sqrt{f_c / f_{in}}, \qquad T_{in} = 1/f_{in} $$

where `L0 = noise_floor_dBc` is a flat phase-noise floor referred to `input_freq_Hz` and
`f_c = cross_freq_Hz` is the 1/f corner (0 = white only). The relation is the usual one between a white
floor and per-edge jitter, $L_0 = (2\pi f_{in})^2\sigma_w^2 / f_{in}$.

* Edge *k* uses the noise sample drawn at edge *k−1*. The original implementation did this, and it is
  kept so results stay bit-exact. It makes no statistical difference.
* A rising edge of `rst_clear` cancels all edges still in flight. A plain `False` disables it.
* Implementation: one process per cell that schedules each delayed edge directly in the kernel's
  future-event list. `jitter_delay_heap` is the original heap + executor version, kept as a reference;
  a test checks they agree.

## Reference clock

`models/ref_clk.py`. Test bench: `tests/models/test_vco_ref.py`.

```python
ref_model(cfg, noiseEn, o_clk)
```

A square wave at `REF_freq`. Each period is $T + \sigma_2 w + \sigma_3 p$ (white and pink
**period** jitter, giving 1/f² and 1/f³ phase noise):

$$ \sigma_2 = \sqrt{10^{L_f/10}\,T/(2\pi)^2}\cdot 2\pi f_2 T, \qquad
   \sigma_3 = \sqrt{f_3^3\, 10^{(L_f-3)/10}\,(f_2/f_3)^2 / f_{ref}^4} $$

with $L_f$ = `REF_noise_floor`, $f_2$ = `REF_1F2_crossover`, $f_3$ = `REF_1F3_crossover`. The
clock then passes two jitter-delay cells (delay T/10 each). The first adds the floor `REF_noise_floor`
(`REF_EnNoiseFloor`); the second is the buffer, with floor `REF_BUFF_noise_floor` and 1/f corner
`REF_BUFF_1F1_crossover` (`REF_BUFF_EnNoiseFloor`).

With the defaults (`REF_1F2_crossover = 0`) only the two floors are active:
$L = 10\log_{10}(10^{-17} + 10^{-16.2}) = -161.4$ dBc/Hz (tested).

## VCO

`models/vco_model.py`. Test bench: `tests/models/test_vco_ref.py`.

```python
vco_model(cfg, noiseEn, i_Vctrl, o_lop, o_lon)
```

* Frequency: $f = f_c + K_{VCO} V_{ctrl}$ with $f_c$ = `VCO_center_freq` = `REF_freq · Divide_N`. If
  `VCO_nonLin` is set: $f = f_c + K_{VCO}\,(V + K_{nl}\sin(\pi V V_{range}/2))$. The frequency is clamped at ≥ 5 % of $f_c$.
* Phase noise: period jitter as in the reference (parameters `VCO_noise_floor`,
  `VCO_1F2_crossover`, `VCO_1F3_crossover`), plus a floor cell (`VCO_noise_floor`,
  `VCO_EnNoiseFloor`, delay T/10). The resulting profile (tested to ±1.5 dB) is

$$ L(f) \approx L_f \left(\frac{f_2}{f}\right)^2\left(1 + \frac{f_3}{f}\right) + L_f $$

* Each half period is truncated to whole attoseconds (`int(...)`) and the remainder is not carried
  over: see the [resolution limit](architecture.md#1-event-driven-simulation-in-attoseconds).
* `debug_monitors = True` drives monitor signals (`freq_GHz`, `period_error`, …) for `.vcd`
  viewing. They are off by default because they cost time.

## PFD

`models/PFD_model_mpfb.py`. Test bench: `tests/models/test_pfd.py`.

```python
PFD_model(cfg, noiseEN, ID, i_ref, i_clk_feedback, o_up, o_dwn)
```

A tri-state phase-frequency detector with delayed reset:

* REF ↑ sets UP, feedback ↑ sets DWN. Both pass a jitter-delay cell (delay `PFD_prop_delay`, floor
  `dBcpHzf0_PFD` referred to `REF_freq`, corner `PFD_fcross`, seeds `noise_seed_PFD_UP[ID]`, `noise_seed_PFD_DWN[ID]`).
* When both delayed outputs are high, a reset pulse travels through a noiseless cell (`rstDelay`) and
  clears both.
* Pulse widths, with Δ = t_fb − t_ref:

$$ W_{UP} - W_{DN} = \Delta, \qquad \min(W_{UP}, W_{DN}) = d_{rst} + d_{prop} $$

* Noise: each of the four edges per cycle (UP ↑, UP ↓, DN ↑, DN ↓) gets an independent sample, so
  the timing error of the net charge has variance $4\sigma_{PFD}^2$ (tested).
* **Quirk.** If REF and feedback edges coincide to the attosecond, the model takes its "should not
  occur" branch and resets without `rstDelay`, so both pulses last only `PFD_prop_delay`. Net charge is
  unaffected. Documented by `test_exactly_coincident_edges_reset_immediately`.

## Charge pump

`models/CP_model_mpfb.py`. Test bench: `tests/models/test_cp.py`.

```python
CP_model(cfg, noiseEn, ID, i_updt, i_up, i_dwn, i_nomCurr, o_current)
```

* Currents: $I_{up} = I(1 - m/2)$, $I_{dn} = I(1 + m/2)$, with $I$ = `i_nomCurr` and
  $m$ = `CP_missmatch[ID]` ~ N(`CP_missmatch_avg`, `CP_InternalMismatch_sigma_rel`·avg).
* Output: UP only → $+I_{up}$; DWN only → $-I_{dn}$; both → $I_{up} - I_{dn}$. Charge per cycle:

$$ Q = I_{up} W_{UP} - I_{dn} W_{DN} $$

* Dead time: the three branches are delayed by `tau[ID]` ~ N(`tau_avg`, `DeadTime_sigma_rel`·avg),
  and pulses shorter than `tau` are scaled by width/tau. Default `tau_avg = 0` (off).
* Noise (`noiseEn`, `TEMP_K > 0`): one sample per `i_updt` (VCO) edge, only pushed to the output while
  the CP conducts:

$$ \sigma_i = \sqrt{4 k_B T\,\gamma\, g_m \cdot f_s/2}, \qquad g_m = \text{gmId}\cdot I, \quad f_s = \text{sampleNoise\_CP\_Freq} $$

* Multipath design: the top builds the M branch currents from $2^{M-1}$ unit sources
  (`Icp_mismatch_weighted_vect`, unit mismatch `CP_sigma_rel`). The nominal weights are
  $w_i = 2^{-(i+1)}$ for $i < M-1$, and $w_{M-1} = 2^{-(M-1)}$.
* **Known issue:** see [CP flicker noise](#known-issues-summary).

## Loop filters

Test bench: `tests/models/test_loop_filter.py`.

**Design equations** (`parameters._recompute`). With $\omega_c = 2\pi\,\text{PLL\_Bw\_Hz}/1.56$ and
$\varphi$ = `phi_m_deg`:

$$ \tau_2 = \frac{\tan(\varphi/2 + \pi/4)}{\omega_c},\quad R_z = \frac{\tau_2}{C_z},\quad
   \tau_1 = \frac{1}{\omega_c^2\tau_2},\quad C_p = \frac{\tau_1 C_z}{R_z C_z - \tau_1},\quad C_s = C_p/10 $$

$$ I_{cp} = \frac{2\pi N \omega_c (C_z + C_p)}{2\pi K_{VCO} R_z C_z}, \qquad V_{offset} = -\frac{3.5\, T_{vco} I_{cp}}{C_s} $$

With the defaults: Rz = 614.5 Ω, Cz = 300 pF, Cp = 45.8 pF, Cs = 4.58 pF, Icp = 13.98 mA. The
resulting continuous-time loop has a zero at 863 kHz, |T|² peaking of 2.6 dB at 1.5 MHz, and −3 dB
at 3.95 MHz.

### `loop_filter_model_exact_dynamic` (continuous, `models/loop_filter_model.py`)

```python
loop_filter_model_exact_dynamic(cfg, noiseEn, i_updt, i_current_input, o_voltage_output)
```

Cz in series with Rz, parallel Cp. It updates on every `i_updt` edge and every current change, using
exact exponentials over the elapsed time (operator splitting):

$$ v_c \leftarrow v_o + (v_c - v_o)e^{-\Delta t/R_zC_z},\qquad
   v_o \leftarrow a\,v_o + (1-a)(R_z i + v_c),\ a = e^{-\Delta t/R_zC_p} $$

Step response (tested to < 0.5 %):
$v(t) = \frac{I}{C}\,[t + (\tau_z - \tau_p)(1 - e^{-t/\tau_p})]$, with $C = C_z + C_p$,
$\tau_z = R_zC_z$ and $\tau_p = R_zC_zC_p/C$.

### `loop_filter_model_swtchd_dynmic` (sampled, `models/sampled_loop_filter_model.py`, used by the MPFB tops)

```python
loop_filter_model_swtchd_dynmic(cfg, noiseEn, i_updt, i_switch, i_current_input, o_voltage_output)
```

* Switch open (`i_switch` low; the tops use inverted REF): the CP current integrates on Cs. At the
  falling switch edge, Cs is pre-charged to `Voffset`.
* Switch closed: Cs shares its charge with Cp ($v_o = (C_s v_s + C_p v_o)/(C_s + C_p)$), then the
  network relaxes with $\tau_3 = R_z(C_p + C_s)$.
* Noise: Rz thermal noise $\sigma_v = \sqrt{4k_BTR_z f_s/2}$, first-order low-pass filtered with
  $\tau = R_z C_pC_z/(C_p+C_z)$ and added to the output.
* Tested: equal charge steps give equal voltage steps (linearity).

## Divider

`models/lo_divider.py`. Test bench: `tests/models/test_divider_mash.py`.

```python
lo_divider_ideal(cfg, i_div, noiseEn, i_LOP, i_LON, o_LOP_PD, o_LON_PD)
```

Counts both edges of the input. The output period is exactly `i_div` input periods. A new ratio on
`i_div` takes effect at the start of the next output period, with no partial periods (tested). Ratios
0 and 1 pass the input through. There is no noise: `noiseEn` is ignored, so `noiseEn_DIV` has no effect
in the MPFB tops.

`lo_divider_jitter(cfg, noiseEn, i_div, i_LOP, i_LON, o_LOP_PD, o_LON_PD)` is a counter followed by a
jitter-delay cell (`dBcpHzf0_DIV`, `DIV_fcross`, `noise_seed_DIV`). Only the legacy single-path tops use it.

## MASH ΔΣ modulator

`models/SD_modulator.py`. Test bench: `tests/models/test_divider_mash.py`.

```python
mash_modulator(cfg, i_clk, i_rst, i_ce, i_alpha, o_valid, o_y)
```

* Order `SDM_order` (k), accumulator width `frac_width`. Input $\alpha$ = `i_alpha / 2^frac_width`
  (the tops use `frac_alpha`, the fractional part of `Divide_N`).
* Output $y[n]$ with average α, range MASH-1 {0, 1}, MASH-2 {−1…2}, MASH-3 {−3…4}. The quantization
  error is shaped by $(1 - z^{-1})^k$ (+20 dB/dec per order, tested).
* `o_valid` goes high after k enabled cycles. In the tops it enables the MPFB accumulator.
* `i_ce` gates updates. The tops never enable it in integer mode.
* Options: LSB dither from a 16-bit LFSR (`dither_enable`, first-order shaped with `ditherShapping`,
  seed `dither_seed`), and HK-MASH feedback (`HK_a`).

## MPFB path selector

`models/multipath_selector.py`. Test bench: `tests/models/test_mpfb_selector_accumulator.py`.

```python
multipath_feedback(cfg, noiseEn, i_div, i_xtend, i_clk_vco, i_pSel, o_clk_FB)    # Pxtn top
multipath_feedback_V2(cfg, noiseEn, i_div, i_pSel, i_clk_vco, o_clk_FB)          # sPxtn tops
```

* **Retimer**: a chain of VCO-clocked flip-flops re-samples the divider output: 2, 3 or 5 stages for
  SDM order 1, 2 or 3. Stage s is s VCO periods after stage 0.
* **Muxes** (V1): path M−1 always takes stage 0. Path i < M−1 takes stage 0 if `pSel` bit (M−2−i) is 0;
  otherwise it takes stage 1, 2 or 4 for `xtend` = 0, 1, 2. Path 0 therefore corresponds to the `pSel` MSB.
  `xtend` ≥ 1 needs SDM order 3, which provides 5 stages.
* **Output flip-flops**: each path re-samples its mux output with the VCO and drives `o_clk_FB[i]`.
* V2 (smart pulse extension): `i_pSel` is a list of 2-bit codes, one per path (0, 1, 2 or 3 → 0, 1, 2 or 4 periods).
* Every flip-flop is followed by a jitter-delay cell. Delay mismatch: `retim_prop_dly`,
  `output_FF_prop_dly` ~ N(20 ps, `*_sigma_rel`·20 ps). Noise floors `retim_noise_floor` and
  `output_FF_noise_floor`, referred to the VCO frequency.
* Only the **output** FF jitter reaches the PFDs. The output FFs re-sample the retimer output, which
  absorbs the retimer jitter (25 fs against about 60 ps of margin).
* The flip-flops are event-driven: they wait for D ≠ Q and then for the next clock edge. This is
  equivalent to `@always(clk.posedge)` and faster.

## MPFB accumulator

`models/accumulator_mpfb.py`. Test bench: `tests/models/test_mpfb_selector_accumulator.py`.

```python
multpfb_accumulator_fxp(cfg, i_clk, i_ce, i_rst, i_mash, i_alpha, o_sel_int, o_xtend, o_frac_Qnoise)   # Pxtn
multpfb_accumulator_V4_fxp(cfg, i_clk, i_ce, i_rst, i_mash, i_alpha, i_lut_sel, o_sel_int, o_frac_Qnoise)  # sPxtn
```

* Fixed-point (`frac_width` bits). It accumulates the MASH error α − y into the quantization error q
  (`o_frac_Qnoise`, float monitor), with an offset of 0, 1 or 2 for MASH-1, MASH-2 or MASH-3.
* It commands $Q_{cmd} = \text{factor}(xtend)\cdot pSel / 2^{M-1}$, with factor 1, 2 or 4. Tested:
  $|q - Q_{cmd}| \le \text{factor}\cdot 2^{-(M-1)}$ whenever $q \ge 0$.
* MASH-1 never needs extension (`xtend = 0`, q ∈ [0, 1)).
* **MASH-2 limitation**: q spans about [−0.3, 1.7]. Pulse extension can only add charge, so for
  q < 0 the command saturates at 0. This is a likely reason why the Pxtn top cancels MASH-2/3
  quantization noise much less well than MASH-1 (see [examples.md](examples.md#example-3-mpfb-pll-the-project-top)).
* **Known issue**: MASH-3 can crash it; see below.
* V4 (sPxtn) uses LUTs of path combinations with dynamic element matching (`dem_mode`: external,
  LFSR or round-robin; `lfsr_*` parameters) and requantization (`requantizer_order`, `enRequantizer`).

## Other and legacy models

| File | Status |
|---|---|
| `PFD_model.py`, `CP_model_event.py`, `lo_divider_jitter` | single-path models used by the `*_mSource` tops |
| `mpfb_model_cppll_*_mSource.py`, `multiSource_Sweep.py` (old) | the `_mSource` tops fail at elaboration (`float(param.tau)` on an array in `CP_model_event`); `multiSource_Sweep.py` has been rewritten on the Pxtn top |
| `loop_filter_model_state_space_exact` (both filter files) | older state-space filter (uses scipy `expm`) |
| `vco_model_period.py`, `period_delay_drvr.py` | experimental period-domain VCO |
| `DelayCodeBlock_model.py` | delay-code DAC experiment |
| `multpfb_accumulator`, `_requantizer`, `V3`, `V4` (float) | earlier accumulator versions |

## Known issues summary

Each issue below is pinned by a test, so you will notice when it changes.

| Issue | Effect | Test | Suggested fix |
|---|---|---|---|
| **CP flicker noise ignores `CP_fcross`.** `CP_model_mpfb` scales the pink source with the *white* sigma (`sigma_1f_up = sqrt(4kTγ gm fs/2)`), and the pink source has std ≈ 4.1 | CP current noise ≈ 3.6× (≈ +11 dB) the thermal value even with `CP_fcross = 0`. This likely explains why the CP is 98 % of the jitter budget | `test_cp.py::test_flicker_noise_follows_cp_fcross` (xfail, strict) | use `param.sigma_1f_up/dwn` (as `CP_model_event` does) and normalize the pink source |
| **MPFB accumulator overflows with MASH-3.** `w_error_q` cannot hold α − 4 | `ValueError: intbv value … < minimum` when the MASH-3 output reaches +4 (rare for small α) | `test_mpfb_selector_accumulator.py::test_accumulator_accepts_full_mash3_range` (xfail, strict) | widen `w_error_q` to the MASH-k range [−(2^(k−1)−1), 2^(k−1)] |
| MASH-2: the accumulator cannot command q < 0 | part of the quantization error is not cancelled | `test_accumulator_mash2_tracks_when_target_is_non_negative` (documents it) | design choice; the sPxtn/V4 path addresses higher orders |
| PFD resets without `rstDelay` when edges coincide exactly | shorter pulses in that cycle (net charge unchanged) | `test_pfd.py::test_exactly_coincident_edges_reset_immediately` | treat coincidence like the normal path |
| VCO half periods truncated to whole as, remainder dropped | effects below about −175 dBc/Hz in-band disappear | `test_vco_ref.py` (tolerances), study FF5–FF7 | carry the fractional remainder (phase accumulator) |

A strict `xfail` test **fails** once the issue is fixed (it "unexpectedly passes"). That is the signal to
remove the `xfail` mark, and the test then guards the fix.
