---
name: codegen-generators
description: Turn static configuration into compiled moji kernels - the generator pattern behind routers, per-model serializers, and persisted-operation merges. Use whenever repetitive per-schema, per-route, or per-operation hot-path code could be generated, whenever hitting the 8-parameter extension ceiling, and whenever shipping kernels to machines without the Mojo toolchain. Trigger on "generate a kernel per", "route table", "serializer for this model", "persisted operations", "deploy without mojo", "arity limit".
---

# The generator pattern: data -> source -> native

When hot-path structure is known before runtime (a route table, a model
schema, a persisted GraphQL operation), do not interpret it per request -
render it to moji-subset Python source at startup, jit it, and dispatch
one native call. Reference implementation:
`dttah.moji.serializer` (schema in, byte-exact
JSON serializer kernel out).

## The recipe

1. Generator emits a module of decorated functions (literal byte writes,
   digit-loop itoa, scaffold matching - whatever the config dictates).
2. Write it to a real file and import it (inspect needs source on disk).
3. Compile once at startup; disk cache makes restarts free.
4. Keep a pure-Python equivalent for the differential test: generated
   kernel vs generated Python, byte-exact.

## The arity ceiling and its standard escape

Extension functions take at most 8 parameters (buffers and arrays cost
2 each: pointer + length/shape). The packing idiom: fold every int/bool
column and every string's (start, end) offsets into ONE 2-D int64 meta
array, and concatenate all byte columns into ONE blob. Signature becomes
(meta, blob, out) regardless of schema width.

## Splicing beats parsing

For merge/transform work over known-shape JSON, never parse: match the
literal scaffold (GraphQL mandates field order; you control the
upstream query), capture raw value spans (escape-aware for strings,
digit spans for numbers), and splice with moji.copy_bytes - tokens and
escaping preserved verbatim, output byte-exact by construction.

## Shipping

`moji.bundle(path)` copies every compiled specialization with a
manifest; `moji.load_bundle(path)` runs them on machines with no Mojo
toolchain and refuses (loudly) to compile new signatures. Deploy-time
config (route tables, operation manifests) can therefore compile in CI
and ship as .so files.
