---
name: kernel-correctness
description: Verify a moji kernel does what its Python does, and respect kernel contracts. Use whenever validating or testing a jitted function, whenever results differ between python and kernel, whenever floats drift, on any segfault or garbage output from a kernel, and before shipping any kernel. Trigger on "is the kernel correct", "results differ", "fuzz this", "verify", "segfault", "bounds".
---

# Kernel correctness

## The tools

- `moji.verify(fn, *args, ulps=4)` runs the original Python and the
  kernel on independently cloned inputs and compares returns, raised
  exception types, and every buffer/array mutation.
- `moji.fuzz(fn, trials=200, seed=0, ulps=4)` generates random arguments
  from the specialization's types and hunts counterexamples.
- Divergences come back classified: bounds-contract, float ulp-drift
  (FMA class), or genuine mismatch. Read the class before debugging.

## The contracts (kernels are C-speed, C-rules)

- No bounds checks. No negative-index wrapping (Python wraps -1; kernels
  read out of bounds). Caller guarantees index validity.
- Ints are 64-bit and wrap; Python bigints do not.
- Strict float codegen may FMA-contract: drift grows with reduction
  length - widen `ulps` proportionally. fastmath results are allclose,
  never bit-equal.

## The soundness rule (learned from a segfault)

`fuzz` assumes any combination of argument sizes is valid. Kernels whose
contract couples sizes (an out buffer sized to input, slot arrays,
"out >= 2x src") must NOT be fuzzed with independent generators: an
out-of-bounds WRITE corrupts the process heap and poisons later trials
or segfaults. Drive those with a hand loop over `verify()` using
invariant-respecting arguments.

## Ship gate

A kernel ships with: a pinned test asserting parity against its Python
(byte-exact for bytes/ints, calibrated ulps for floats), edge cases
(empty, negative, boundary sizes) covered, and its size-coupling
contract written in the docstring.
