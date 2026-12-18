# Study: why MPFB output flip-flop noise is weighted by the CP currents

*Integer-mode noise study, 26 Nov 2026. Scripts: `studies/mpfb_ff_pfd_noise/` (85 cases).
Short version: `examples/mpfb_ff_noise.py`. Regression tests: `tests/test_slow_statistics.py`.*

## Summary

* The loop only sees the **total** CP charge. A timing error in path $i$ therefore counts with
  weight $w_i = I_i/I_{cp}$, and the equivalent feedback jitter is $e_{eff} = \sum_i w_i e_i$.
* With independent flip-flops the output noise power scales as $\sum_i w_i^2$. With the binary CP
  weights, $\sum_i w_i^2 = \tfrac13 + \tfrac23 4^{-(M-1)}$.
* The output noise is therefore almost **independent of M**: −0.13 dB from M = 4 to 10 in theory,
  −0.14 dB simulated. It sits 4.77 dB below a single flip-flop (4.5 dB simulated).
* The MSB path (FF0, $w = \tfrac12$) produces about **75 %** of the flip-flop noise; each further path is
  6 dB lower.
* The PFDs follow the same law. They are 8 dB above the flip-flops because their jitter enters four
  times per cycle and is referred to $f_{ref}$ instead of $f_{vco}$.
* Theory and simulation agree within 0.1–0.3 dB in-band once the closed-loop gain is included
  (+1.18 dB average over 0.2–1 MHz).

## Set-up

* Pxtn top, unmodified. Noisy blocks are selected by wrapping `out_jitter_FF`, `retim_jitter_FF` and
  `PFD_model` at runtime, each case in a fresh process.
* **Integer mode**: `Divide_N = 50` and the MASH never enabled, so the accumulator never runs and
  `pSel = xtend = 0`. All paths carry the same retimed divider edge, and there is no quantization noise.
  A noiseless run gives −275 dBc/Hz (floor) and N = 50.000000000.
* f_ref = 250 MHz, f_vco = 12.5 GHz, BW 3.7 MHz, φ_m = 50°, I_cp = 13.98 mA, Rz = 614.5 Ω, Cz = 300 pF,
  Cp = 45.8 pF, Cs = 4.58 pF. No static mismatch, SDM order 1.
* Output FF floor −155 dBc/Hz at f_vco. PFD floor −170 dBc/Hz at f_ref. Retimer FFs and every other
  block noiseless. Derived seeds: 0 duplicate seeds in every case.
* 20 000 reference cycles per case, 5 µs skipped. Welch with Hann window and 2¹⁸ points.
  "In-band" = power average of L(f) over 0.2–1 MHz.

## 1. Path model

In integer mode every path starts from the same retimed divider edge $t_d[n]$. Path $i$ adds the FF
delay $\tau$ and its own jitter:

$$ t_{fb,i}[n] = t_d[n] + \tau + e_i[n] $$

The jitter-delay cell's per-edge jitter is

$$ \sigma = \frac{1}{2\pi}\sqrt{10^{L_0/10}\,T_{in}} \quad\Rightarrow\quad \sigma_{FF} = \frac{1}{2\pi}\sqrt{10^{-15.5}\cdot 80\ \text{ps}} = 25.3\ \text{fs} $$

A direct probe measured 25.6 fs. The paths have different seeds, so $\mathbb{E}[e_ie_j] = \sigma_{FF}^2\delta_{ij}$.

## 2. Charge summation: where the weight comes from

PFD $i$ measures $\Delta t_i[n] = t_{fb,i}[n] - t_{ref}[n] = \Delta t_0[n] + e_i[n]$. Its CP branch
delivers $Q_i = I_i\,\Delta t_i$; with no UP/DOWN mismatch, the common reset pulse cancels. The branches
drive one node (`w_FLT_current = sum(w_CP_current)`), so

$$ Q[n] = \sum_i I_i\,\Delta t_i[n] = I_{cp}\Big(\Delta t_0[n] + \sum_i w_i\,e_i[n]\Big), \qquad w_i = \frac{I_i}{I_{cp}},\ \ \sum_i w_i = 1 $$

The M-path loop behaves exactly like a single-path loop with current $I_{cp}$ and feedback jitter

$$ e_{eff}[n] = \sum_i w_i\,e_i[n] $$

The loop gain uses the total current, so it is the same for every M.

## 3. Binary weights

The branches are built from $2^{M-1}$ unit sources (`parameters._recompute`):

$$ w_i = 2^{-(i+1)}\ (i = 0,\dots,M-2), \qquad w_{M-1} = 2^{-(M-1)} $$

## 4. Variance of the equivalent jitter

$$ \operatorname{Var}(e_{eff}) = \mathbf w^T\mathbf C\,\mathbf w \;\Rightarrow\;
\begin{cases} \sigma_{FF}^2\sum_i w_i^2 & \text{independent FFs} \\ \sigma_{FF}^2 & \text{fully correlated (}e_i = e\text{, }\sum w_i = 1\text{)} \end{cases} $$

$$ \sum_i w_i^2 = \sum_{i=0}^{M-2}4^{-(i+1)} + 4^{-(M-1)} = \tfrac13 + \tfrac23\,4^{-(M-1)} \;\xrightarrow{M\to\infty}\; \tfrac13 \;(-4.77\ \text{dB}) $$

The MSB term $w_0^2 = 1/4$ alone is 75 % of the sum, so adding paths barely matters. The best
possible case for a fixed total current is equal weights (Cauchy–Schwarz):
$\sum w_i^2 \ge 1/M$, i.e. $-10\log_{10}M$. Binary weighting, which the charge DAC needs, gives up that averaging.

| M | Σw² | 10 log Σw² | vs M = 4 | equal weights | FF0 share |
|---|---|---|---|---|---|
| 1 | 1 | 0 | | 0 | 100 % |
| 4 | 0.34375 | −4.64 dB | 0 | −6.02 dB | 72.7 % |
| 5 | 0.33594 | −4.74 dB | −0.10 | −6.99 dB | 74.4 % |
| 6 | 0.33398 | −4.76 dB | −0.13 | −7.78 dB | 74.9 % |
| 8 | 0.33337 | −4.77 dB | −0.13 | −9.03 dB | 75.0 % |
| 10 | 0.33333 | −4.77 dB | −0.13 | −10.00 dB | 75.0 % |

The share of a single FF is $w_k^2/\sum_i w_i^2$, which drops 6.02 dB per index.

## 5. From jitter to L(f)

White feedback timing noise sampled at $f_{ref}$ has $S_e = \sigma_{eff}^2/f_{ref}$. In-band, the VCO edges
follow the feedback edges in time, through $T(f) = G/(1+G)$:

$$ L(f) = (2\pi f_{vco})^2\,\frac{\sigma_{eff}^2}{f_{ref}}\,|T(f)|^2 $$

$$ \boxed{L_{FF}(f) = L_{0,FF} + 10\log_{10}N + 10\log_{10}\sum_i w_i^2 + 10\log_{10}|T(f)|^2} $$

For one FF: −155 + 16.99 = −138.0 dBc/Hz. For M = 5 independent FFs: −142.75 dBc/Hz. The loop
($f_z$ = 863 kHz, $|T|^2$ peak 2.6 dB at 1.49 MHz, −3 dB at 3.95 MHz) adds +1.18 dB on average over
0.2–1 MHz. The continuous-time model used is

$$ Z(s) = \frac{1+sR_zC_z}{s(C_z+C_p)\big(1+sR_z\frac{C_zC_p}{C_z+C_p}\big)},\quad G(s) = \frac{I_{cp}K_{VCO}Z(s)}{Ns},\quad T = \frac{G}{1+G} $$

![closed loop](img/fig5_closed_loop.png)

| case | σ_eff² | flat level | + \|T\|² band avg | simulation | diff |
|---|---|---|---|---|---|
| one FF (shared seed), M = 5 | σ_FF² | −138.01 | −136.83 | −137.16 | −0.33 dB |
| independent FFs, M = 5 | Σw² σ_FF² | −142.75 | −141.57 | −141.67 | −0.10 dB |
| independent PFDs, M = 5 | 4 Σw² σ_PFD² | −134.74 | −133.56 | −133.57 | −0.01 dB |

![FF spectra](img/fig1_ff_spectra.png)

*Between about 2 and 20 MHz the simulation rolls off up to about 3 dB earlier than the continuous-time
model, which leaves out the sampled Cs stage. In-band and at high offsets they match.*

## 6. Results vs M (all output FFs noisy, 3 seeds)

| M | L 0.2–1 MHz [dBc/Hz] | jitter 100k–100M | theory vs M = 4 | sim vs M = 4 |
|---|---|---|---|---|
| 4 | −141.56 ± 0.08 | 2.40 fs | 0.00 | 0.00 |
| 5 | −141.67 ± 0.19 | 2.38 fs | −0.10 | −0.11 |
| 6 | −141.71 ± 0.13 | 2.36 fs | −0.13 | −0.15 |
| 7 | −141.69 ± 0.13 | 2.37 fs | −0.13 | −0.13 |
| 8 | −141.71 ± 0.12 | 2.36 fs | −0.13 | −0.15 |
| 9 | −141.70 ± 0.12 | 2.36 fs | −0.13 | −0.14 |
| 10 | −141.70 ± 0.12 | 2.36 fs | −0.13 | −0.14 |

Independent minus correlated (all FFs sharing one seed): **−4.51 dB at M = 5** and −4.55 dB at
M = 8, against −4.74 / −4.77 dB in theory. The correlated level is identical at M = 5 and M = 8, since
the weights always add up to 1.

![level vs M](img/fig2_level_vs_M.png)

## 7. Each flip-flop on its own

| FF k | w_k | M = 5: L in-band | share sim / theory | M = 8: L in-band | theory L_1FF + 20 log w_k |
|---|---|---|---|---|---|
| 0 | 0.5 | −142.99 | 76.5 % / 74.4 % | −142.99 | −142.85 |
| 1 | 0.25 | −149.85 | 15.8 % / 18.6 % | −149.85 | −148.87 |
| 2 | 0.125 | −154.49 | 5.4 % / 4.7 % | −154.49 | −154.89 |
| 3 | 0.0625 | −161.16 | 1.2 % / 1.2 % | −161.16 | −160.91 |
| 4 | 0.0625 (M=5) / 0.03125 | −161.19 | 1.2 % / 1.2 % | −166.93 | −166.93 |
| 5 | 0.015625 | | | −191.55 | −172.95 |
| 6, 7 | 0.0078125 | | | floor | −178.97 |

The single-FF powers add up to the all-noisy result (−141.83 vs −141.67 dBc/Hz at M = 5). FF5–FF7 at
M = 8 fall below the VCO model's 1 as resolution (see [known issues](../models.md#known-issues-summary)). Their theoretical
share is < 0.1 %.

![per FF](img/fig3_per_ff.png)

**Design takeaway:** the flip-flop noise budget is set by the FF0 path. Making FF0 x dB quieter lowers
the total FF noise power by about 0.75·x dB; the small branches barely matter.

## 8. PFD noise

Each PFD has jitter cells on UP and DWN; −170 dBc/Hz at $f_{ref}$ gives $\sigma_{PFD} = 31.8$ fs per edge.
Every edge draws a new sample, so four samples per cycle enter the net charge (UP ↑, UP ↓, DN ↑, DN ↓):

$$ L_{PFD} = L_{0,PFD} + 10\log_{10}4 + 20\log_{10}N + 10\log_{10}\sum_i w_i^2 + 10\log_{10}|T|^2 $$

That predicts −133.56 dBc/Hz in-band at M = 5 and the simulation gives −133.57. The gap to the
flip-flops is $(-170 + 6.02 + 33.98) - (-155 + 16.99) = 8.0$ dB, simulated 8.1 dB. A model with only the
two rising edges would predict 5 dB. The PFD level is flat in M (−0.05 dB from M = 4 to 10), and single
PFDs share 77 / 16 / 5 / 0.9 / 0.9 % at M = 5.

![PFD spectra](img/fig4_pfd_spectra.png)

## 9. Limits and remarks

* **Retimer FFs** do not contribute. The output FFs re-sample the retimer output with the VCO
  (25 fs of jitter against about 60 ps of margin). A multisource run with retimers on gave the same level
  as output FFs alone.
* Assumptions: linear PFD/CP, no UP/DWN mismatch, no dead time, no branch-current mismatch. With
  mismatch, use the actual $w_i = I_i/\sum I$ from `Icp_mismatch_weighted_vect`.
* In fractional mode the same $\sum w_i^2$ law is expected for the output FFs, plus the quantization
  noise. Not simulated yet.
* Statistics: 3 seeds × 80 µs for the M sweeps, 2 seeds for single paths; in-band spread
  ±0.05–0.19 dB.
