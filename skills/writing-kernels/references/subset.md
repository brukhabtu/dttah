# moji subset reference

## Types
- Scalars: int (64-bit, wraps - unlike Python bigints), float, bool.
- Buffers: bytes (read-only), bytearray (mutable), str (read-only UTF-8).
- Arrays: numpy 1-D/2-D C-contiguous; float64/32, int64/32/16/8,
  uint64/32/16/8. Guarded: non-contiguous raises with rewrite hint.
- Annotate scalars/buffers and the return type; arrays specialise from
  the call.

## Statements
assign (incl. tuple targets/swaps, subscript stores), augmented assign,
if/elif/else, while, for over range(...) or a sequence parameter,
match/case (int literals, |-patterns, True/False, capture with guard, _),
return (incl. tuple), raise ValueError/TypeError/IndexError/RuntimeError/
ZeroDivisionError with a literal message, break/continue.

## Expressions
Arithmetic + - * / // % ** << >> & | ^ (floored division/mod, verified
against Python on all sign combinations); comparisons incl. chains;
bool ops; ternary; math.* whitelist; len() of buffers/arrays; .shape[k];
calls to other @moji.jit functions (inlined) and to self (native
recursion); sum/min/max/any/all over a single-generator comprehension
(min/max raise ValueError on empty, like Python).

## Kernel-only builtins
- moji.local(int|float, N): stack scratch array, N a literal.
- moji.scan_escape(buf, start, end) -> int: SIMD scan for JSON-escape
  bytes.
- moji.copy_bytes(dst, dpos, src, spos, n): SIMD block copy.
Both have pure-Python shims so undecorated calls and differential tests
work.

## Classes
@moji.jitclass: annotated int/float fields live in unboxed slot arrays;
methods compile (self.field rewrites to slot access); __init__ runs as
plain Python; state persists across calls. v1: no method-to-method calls.

## Flags
@moji.jit(nogil=True, eager=False, simd=True, fastmath=False)
- eager=True returns the raw native callable for scalar signatures.
- simd auto-vectorizes classifier-approved loops; fastmath=True is the
  consent switch for reassociated float reductions (allclose, not
  bit-equal).

## Not in the subset (with the usual rewrite)
dict/list/set literals and comprehensions that materialise (use scalars,
moji.local, byte writes); f-strings (write bytes); is/in (== or scan);
zip/enumerate (index with range(len())); calling plain Python (decorate
the callee); try/with/import inside kernels (keep them around the call);
attribute access outside jitclass fields.
