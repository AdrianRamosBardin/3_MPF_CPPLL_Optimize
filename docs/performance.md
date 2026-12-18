# Performance

## Where the time goes

The simulation cost is dominated by the myhdl kernel: signal updates and process activations. The
MPFB PLL needs about 20 kernel events per VCO edge. A 50 000-cycle run at N = 50 has 2.5 M VCO edges.
Cost scales with the number of VCO edges (cycles × N), so twice the cycles or twice N doubles the time.

## Measured speed (Pxtn top, same machine, back to back)

| Run (10 000 reference cycles) | Before | Now |
|---|---|---|
| noise off, VCD on (original script) | 50.9 s | 16.1 s with VCD off (CSV identical) |
| noise off, VCD off | 39.1 s | 16.1 s (2.4×) |
| noise on (original code + noise crash fix, legacy generator) | 78.6 s | 27.0 s (2.9×), buffered generator, derived seeds |

Earlier 2 000-cycle benchmarks (`bench/results.md`) show 5.46 → 2.58 s noise off and 12.31 → 3.51 s
noise on.

## What was optimized

Every structural change was verified **bit-exact** against the golden references recorded before any change:

1. **Buffered noise generator**: 64 k samples per numpy call instead of one call per sample (white
   5.6×, pink 7.7× faster), with a vectorized Voss–McCartney pink generator. It is statistically
   equivalent: PSD level within 0.03 dB, slope −11.49 vs −11.51 dB/dec.
2. **Jitter-delay cell**: each delayed edge is scheduled straight into the kernel's event list,
   replacing the heap, the executor process and the kick signal.
3. **No-op processes removed**: noise processes are created only when noise is on, and CP noise is
   pushed to the output only while the CP conducts.
4. **Event-driven flip-flops**: MPFB flip-flops wait for D ≠ Q instead of waking on every VCO edge.
5. **Python locals instead of Signals** for state that only one process reads (filter state, divider
   counter). Outputs are assigned only when they change.
6. **Debug monitors** (VCO frequency/period signals) are off unless `debug_monitors = True`.

**PyPy** reproduces the goldens but is only 1.3× faster than optimized CPython, so it is not used.

## Tips

* `TRACE_VCD` / `--trace` costs about 30 % and writes large files (27 MB per 2 000 cycles). Use it on short runs.
* Seed-to-seed spread: at 10 k cycles the RMS jitter varies by about ±15 %. More cycles or more seeds are
  better than one long single-seed run for statistics, and `paramSweep.py` runs seeds in parallel.
* Measure speed with `bench/bench_sim.py`, which appends a row to `bench/results.md` per run.
