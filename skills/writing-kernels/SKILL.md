---
name: writing-kernels
description: Write Python functions that compile with moji's @jit decorator. Use whenever writing, converting, or fixing a moji kernel, whenever a @moji.jit function raises MojiTranspileError or "unsupported", whenever deciding if code fits the moji subset, and whenever using moji.local, @moji.jitclass, match/case, comprehensions, or recursion in kernels. Trigger on "make this a kernel", "jit this", "why won't this compile", "moji subset".
---

# Writing moji kernels

moji transpiles a typed Python subset to native code via Mojo. It ships in
the `dttah` package: `uv add "dttah[moji]" --prerelease=allow`, then
`from dttah import moji`. Authors need the Mojo toolchain (the `moji` extra
pulls it in); consumers of `moji.bundle()` output need only `dttah`.

## The fence, in one sentence

Kernels see flat typed memory (scalars, bytes/bytearray/str, numpy
arrays) and can never allocate or walk Python objects - so no dicts,
lists, strings-as-values, f-strings, or arbitrary object calls inside a
kernel. Types are necessary; unboxed layout is what actually admits data.

## Workflow

1. Annotate every parameter and the return (`int`, `float`, `bool`,
   `bytes`, `bytearray`, `str`; arrays pass unannotated). Write plain
   Python in the subset.
2. Call it once with real arguments - compilation is per type signature,
   cached in `~/.cache/moji`.
3. On MojiTranspileError, read the message: every rejection names the
   construct, the line, why the fence exists, and the rewrite. Apply the
   rewrite; do not fight the fence.
4. Run `moji.explain(fn)` to confirm the mental model.

## What works (highlights - full table in references/subset.md)

Loops (`range`, value iteration `for x in seq`), if/while/match,
tuple returns and swaps, chained comparisons, `%` and `//` with Python's
floored semantics, `math.*`, frozen module int/float/bool constants,
`raise ValueError("literal")`, jit-to-jit calls (callee must also be
@moji.jit; it inlines), self-recursion, `moji.local(int|float, N)` stack
scratch, `sum/min/max/any/all` over comprehensions, `@moji.jitclass` for
typed-field classes, `moji.scan_escape`/`moji.copy_bytes` SIMD byte
intrinsics, `moji.bundle`/`load_bundle` for toolchain-free deploys.

Bare list comprehensions, dict/set literals, f-strings, `is`/`in`,
zip/enumerate unpacking, and calling un-jitted Python are rejected with
teaching errors that name the rewrite.
