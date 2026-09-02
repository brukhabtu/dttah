---
name: kernel-speed
description: Make moji kernels fast and know when moji is the wrong tool. Use whenever a jitted function seems slow, whenever deciding if moji fits a workload, whenever call overhead or dispatch cost matters, whenever a loop should vectorize but does not, and whenever choosing eager, simd, or fastmath flags. Trigger on "why is this slow", "should I use moji here", "didn't vectorize", "dispatch overhead", "SIMD".
---

# The moji speed model

Run `moji.explain(fn)` first - it prints specializations, dispatch class,
per-loop SIMD verdicts, and contracts in one place. Most speed questions
end there.

## The two rules that decide everything

1. **Compile amortizes; dispatch never does.** Every call pays ~0.9us
   (lazy) / ~0.7-1.5us (buffers/arrays) / ~0.17us (eager scalar). A
   kernel called per-item loses to plain Python; move the loop inside
   the kernel and pass the whole array.
2. **Right tool check.** moji wins on custom hot loops over thousands of
   items per call that no library already covers. If numpy/orjson/
   msgspec has the exact operation, prefer it; if the data is dicts and
   objects, the boxing toll eats the win (measure the pack cost before
   believing a benchmark).

## Vectorization

- `moji.simd_report(fn)` gives a verdict and reason per loop.
- Legality: unit-stride subscripts, no loop-carried scalars except +/*
  reductions, straight-line bodies. Value-iteration loops are analysed in
  their lowered (indexed) form.
- Float reductions vectorize only under `@moji.jit(fastmath=True)` -
  reassociation changes results at ulp level and requires consent.
  Transcendental-heavy loops are demoted on measurement, not guessed.
- Every vectorized loop keeps a scalar tail; correctness is unchanged.

## Benchmarking discipline

Warm the cache before timing; compare same-run ratios, not absolute
microseconds across runs; assert correctness before every timing; and
state the strongest real baseline (numpy, orjson, a warmed JVM) next to
the number or the number is marketing.
