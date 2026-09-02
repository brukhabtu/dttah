# Copyright 2026 Bruk Habtu
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""moji: a Numba-style @jit decorator backed by the Mojo toolchain.

Decorate a Python function; on first call with a new argument-type
signature, moji transpiles the function's AST to Mojo source, compiles it
to a shared library with `mojo build`, and dispatches through ctypes.
Subsequent calls with the same signature hit the cached native function.

Supported subset (deliberately the Numba sweet spot):
  - int, float, bool scalars
  - arithmetic, comparison, boolean ops, ternary expressions
  - assignments, augmented assignments, annotated assignments
  - for-over-range, while, if/elif/else, break, continue, pass
  - math.* calls (sqrt, sin, cos, tan, tanh, exp, log, ...), abs/min/max
  - float()/int() casts, print()
  - calls to other @moji.jit functions defined in the same module

Documented deviations from CPython (same territory as Numba's):
  - ints are 64-bit machine words, not bignums
  - chained comparisons evaluate the middle operand twice
  - a variable first assigned inside a branch is scoped to that branch
    (Mojo lexical scoping); assign it before the branch instead
"""

import ast
import ctypes
import hashlib
import importlib.util
import inspect
import os
import shutil
import subprocess
import textwrap
import weakref
from pathlib import Path

_MISSING = sentinel("MISSING")

_SCAN_ESCAPE_MOJO = """
def _moji_scan_escape(p: UnsafePointer[UInt8, MutAnyOrigin],
                      start: Int, end: Int) -> Int:
    var i = start
    while i + _W_UInt8 <= end:
        var v = p.load[width=_W_UInt8](i)
        var m = v.eq(34) | v.eq(92) | v.lt(32)
        if m.reduce_or():
            var j = i
            while j < i + _W_UInt8:
                var c = p[j]
                if c == 34 or c == 92 or c < 32:
                    return j
                j += 1
        i += _W_UInt8
    while i < end:
        var c = p[i]
        if c == 34 or c == 92 or c < 32:
            return i
        i += 1
    return end
"""

_COPY_BYTES_MOJO = """
def _moji_copy_bytes(dst: UnsafePointer[UInt8, MutAnyOrigin], dpos: Int,
                     src: UnsafePointer[UInt8, MutAnyOrigin], spos: Int,
                     n: Int) -> Int:
    var i = 0
    while i + _W_UInt8 <= n:
        dst.store(dpos + i, src.load[width=_W_UInt8](spos + i))
        i += _W_UInt8
    while i < n:
        dst[dpos + i] = src[spos + i]
        i += 1
    return n
"""

__all__ = [
    "MojiCompileError",
    "MojiError",
    "MojiTranspileError",
    "bundle",
    "copy_bytes",
    "explain",
    "fuzz",
    "info",
    "jit",
    "jitclass",
    "load_bundle",
    "local",
    "scan_escape",
    "simd_report",
    "verify",
]

__version__ = "0.1.0"
# The Mojo release this moji was verified against (tests/run_all.py).
# Mojo syntax is still moving; a different toolchain may break codegen.
TESTED_MOJO = "Mojo 1.0.0b2"

# --------------------------------------------------------------------------
# type mapping
# --------------------------------------------------------------------------

_PY_TO_MOJO = {int: "Int", float: "Float64", bool: "Bool"}
_PY_TO_CTYPES = {int: ctypes.c_int64, float: ctypes.c_double, bool: ctypes.c_bool}
_TYPECODE = {int: "i", float: "d", bool: "b", bytes: "s", bytearray: "m", str: "u"}
_BUFFER_TYPES = (bytes, bytearray, str)  # str: read-only UTF-8 view
_MUTABLE_BUFFERS = (bytearray,)
try:
    import numpy as _np
except ImportError:
    _np = None
# numpy dtype name -> (Mojo element type, DType name)
_NP_DTYPES = {
    "float64": ("Float64", "float64"),
    "float32": ("Float32", "float32"),
    "int64": ("Int64", "int64"),
    "int32": ("Int32", "int32"),
    "int16": ("Int16", "int16"),
    "int8": ("Int8", "int8"),
    "uint64": ("UInt64", "uint64"),
    "uint32": ("UInt32", "uint32"),
    "uint16": ("UInt16", "uint16"),
    "uint8": ("UInt8", "uint8"),
}


def _is_array_key(t) -> bool:
    return isinstance(t, tuple) and t and t[0] == "nd"


_ANN_TO_PY = {
    "int": int,
    "float": float,
    "bool": bool,
    "None": None,
    "bytes": bytes,
    "bytearray": bytearray,
    "str": str,
}

_MATH_FNS = {
    "sqrt",
    "sin",
    "cos",
    "tan",
    "asin",
    "acos",
    "atan",
    "atan2",
    "sinh",
    "cosh",
    "tanh",
    "exp",
    "log",
    "log2",
    "log10",
    "floor",
    "ceil",
    "trunc",
    "fmod",
    "hypot",
    "cbrt",
    "erf",
}
_MATH_CONSTS = {
    "pi": repr(3.141592653589793),
    "e": repr(2.718281828459045),
    "tau": repr(6.283185307179586),
    "inf": "Float64.MAX_FINITE * 2",
}
_BUILTIN_CALLS = {"abs": "abs", "min": "min", "max": "max", "print": "print"}
_EXC_TYPES = {
    "ValueError": ValueError,
    "TypeError": TypeError,
    "IndexError": IndexError,
    "RuntimeError": RuntimeError,
    "ZeroDivisionError": ZeroDivisionError,
}


class MojiError(Exception):
    pass


class MojiTranspileError(MojiError):
    def __init__(self, msg: str, node: ast.AST | None = None, src_lines=None):
        loc = ""
        if node is not None and hasattr(node, "lineno") and src_lines:
            line = src_lines[node.lineno - 1].rstrip()
            loc = f"\n  line {node.lineno}: {line.strip()}"
        super().__init__(msg + loc)


class MojiCompileError(MojiError):
    def __init__(self, mojo_src: str, stderr: str):
        numbered = "\n".join(f"{i + 1:4d} | {ln}" for i, ln in enumerate(mojo_src.splitlines()))
        super().__init__(
            "mojo build rejected the generated source.\n\n"
            f"--- generated Mojo ---\n{numbered}\n\n--- compiler output ---\n{stderr}"
        )


# --------------------------------------------------------------------------
# transpiler
# --------------------------------------------------------------------------

_BINOPS = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Mod: "%",
    ast.FloorDiv: "//",
    ast.Pow: "**",
    ast.BitXor: "^",
    ast.BitAnd: "&",
    ast.BitOr: "|",
    ast.LShift: "<<",
    ast.RShift: ">>",
}
_CMPOPS = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!="}


class _Transpiler(ast.NodeVisitor):
    """Lowers one Python FunctionDef to Mojo source.

    Local variable types are not inferred here. Locals are emitted as
    `var name = <expr>` and Mojo's own type checker does the inference;
    that checker is the reason this transpiler can stay syntax-directed.
    """

    def __init__(
        self,
        fn_def: ast.FunctionDef,
        arg_types,
        export_name: str,
        src_lines,
        registry,
        simd: bool = True,
        fastmath: bool = False,
        fn_globals=None,
    ):
        self.fn_globals = fn_globals
        self.simd = simd
        self.fastmath = fastmath
        self.simd_elems: set = set()
        self._vec = None
        self.fn = fn_def
        self.arg_types = arg_types
        self.export_name = export_name
        self.src_lines = src_lines
        self.registry = registry  # name -> _Dispatcher, for jit-to-jit calls
        self.declared: set[str] = {a.arg for a in fn_def.args.args}
        self.buffers: set[str] = {
            a.arg for a, t in zip(fn_def.args.args, arg_types) if t in _BUFFER_TYPES
        }
        self.mutable: set[str] = {
            a.arg for a, t in zip(fn_def.args.args, arg_types) if t in _MUTABLE_BUFFERS
        }
        self.raises = False
        self._tmp_counter = 0
        self.intrinsics: set = set()
        # name -> (mojo elem type, ndim) for numpy array parameters
        self.arrays: dict[str, tuple] = {
            a.arg: (_NP_DTYPES[str(t[1])][0], t[2])
            for a, t in zip(fn_def.args.args, arg_types)
            if _is_array_key(t)
        }
        self.math_imports: set[str] = set()
        self.helper_defs: list[str] = []  # transpiled callees
        self.lines: list[str] = []
        self.indent = 1

    # -- driver -------------------------------------------------------------

    def build(self) -> str:
        ret_ann = self._return_type()
        assigned = set()
        for n in ast.walk(self.fn):
            if isinstance(n, ast.Assign):
                for t_ in n.targets:
                    for e_ in ast.walk(t_):
                        if isinstance(e_, ast.Name):
                            assigned.add(e_.id)
            elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
                assigned.add(n.target.id)
        shadow = []
        rendered = []
        for a, t in zip(self.fn.args.args, self.arg_types):
            if t in _BUFFER_TYPES:
                rendered.append(f"{a.arg}_ptr: UnsafePointer[UInt8, MutAnyOrigin]")
                rendered.append(f"{a.arg}_len: Int")
            elif _is_array_key(t):
                elem, ndim = self.arrays[a.arg]
                rendered.append(f"{a.arg}_ptr: UnsafePointer[{elem}, MutAnyOrigin]")
                rendered += [f"{a.arg}_s{d}: Int" for d in range(ndim)]
            else:
                if a.arg in assigned:
                    rendered.append(f"{a.arg}__p: {_PY_TO_MOJO[t]}")
                    shadow.append(f"var {a.arg} = {a.arg}__p")
                else:
                    rendered.append(f"{a.arg}: {_PY_TO_MOJO[t]}")
        params = ", ".join(rendered)
        body = self.fn.body
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            body = body[1:]  # strip docstring
        for stmt in body:
            self.visit(stmt)

        if ret_ann is None:
            ret = "None"
        elif isinstance(ret_ann, tuple):
            ret = "Tuple[" + ", ".join(_PY_TO_MOJO[t] for t in ret_ann) + "]"
        else:
            ret = _PY_TO_MOJO[ret_ann]
        eff = " raises" if self.raises else ""
        abi = "" if self.raises else ' abi("C")'
        header = f"@export\ndef {self.export_name}({params}){abi}{eff} -> {ret}:"
        out = []
        if self.simd_elems:
            out.append("from std.sys import simd_width_of")
        if self.math_imports:
            out.append("from std.math import " + ", ".join(sorted(self.math_imports)))
        if self.simd_elems or self.math_imports:
            out.append("")
        for elem in sorted(self.simd_elems):
            out.append(f"comptime _W_{elem} = simd_width_of[{elem}]()")
        if self.simd_elems:
            out.append("")
        if "scan_escape" in self.intrinsics:
            out.append(_SCAN_ESCAPE_MOJO.strip())
            out.append("")
        if "copy_bytes" in self.intrinsics:
            out.append(_COPY_BYTES_MOJO.strip())
            out.append("")
        out.extend(self.helper_defs)
        out.append(header)
        for s in shadow:
            out.append("    " + s)
        out.extend(self.lines or ["    pass"])
        return "\n".join(out) + "\n"

    def _return_type(self):
        ann = self.fn.returns
        if ann is None:
            raise MojiTranspileError(
                f"{self.fn.name}: a return annotation is required "
                "(-> int, -> float, -> bool, -> None, or -> tuple[...])"
            )
        if isinstance(ann, ast.Constant) and ann.value is None:
            return None
        if isinstance(ann, ast.Name) and ann.id in _ANN_TO_PY and _ANN_TO_PY[ann.id] in _PY_TO_MOJO:
            return _ANN_TO_PY[ann.id]
        if (
            isinstance(ann, ast.Subscript)
            and isinstance(ann.value, ast.Name)
            and ann.value.id == "tuple"
        ):
            elts = ann.slice.elts if isinstance(ann.slice, ast.Tuple) else [ann.slice]
            out = []
            for e in elts:
                if not (
                    isinstance(e, ast.Name)
                    and e.id in _ANN_TO_PY
                    and _ANN_TO_PY[e.id] in _PY_TO_MOJO
                ):
                    raise MojiTranspileError(
                        f"{self.fn.name}: tuple returns support scalar elements (int, float, bool)",
                        e,
                        self.src_lines,
                    )
                out.append(_ANN_TO_PY[e.id])
            return tuple(out)
        raise MojiTranspileError(
            f"{self.fn.name}: unsupported return annotation", ann, self.src_lines
        )

    # -- helpers ------------------------------------------------------------

    def emit(self, text: str):
        self.lines.append("    " * self.indent + text)

    def _unsupported(self, node, what):
        raise MojiTranspileError(f"unsupported {what}", node, self.src_lines)

    # -- statements ---------------------------------------------------------

    def visit_Assign(self, node: ast.Assign):
        node = self._lower_reducers(node)
        v = node.value
        if (
            isinstance(v, ast.Call)
            and isinstance(v.func, ast.Attribute)
            and isinstance(v.func.value, ast.Name)
            and v.func.value.id == "moji"
            and v.func.attr == "local"
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            if not (
                len(v.args) == 2
                and isinstance(v.args[0], ast.Name)
                and v.args[0].id in ("int", "float")
                and isinstance(v.args[1], ast.Constant)
                and isinstance(v.args[1].value, int)
                and v.args[1].value > 0
            ):
                self._unsupported(node, "moji.local(int|float, positive integer literal)")
            name = node.targets[0].id
            elem = "Int64" if v.args[0].id == "int" else "Float64"
            size = v.args[1].value
            self.emit(f"var {name}__buf = InlineArray[{elem}, {size}](fill=0)")
            self.emit(f"var {name}_ptr = {name}__buf.unsafe_ptr()")
            self.emit(f"var {name}_s0 = {size}")
            self.arrays[name] = (elem, 1)
            self.declared.add(name)
            return
        if (
            len(node.targets) == 1
            and isinstance(node.targets[0], ast.Tuple)
            and isinstance(node.value, ast.Tuple)
        ):
            tgt = node.targets[0]
            if len(tgt.elts) != len(node.value.elts):
                self._unsupported(node, "unbalanced tuple assignment")
            temps = []
            for v in node.value.elts:  # evaluate RHS first: swaps work
                tmp = f"_tu{self._tmp_counter}"
                self._tmp_counter += 1
                self.emit(f"var {tmp} = {self.expr(v)}")
                temps.append(tmp)
            for t, tmp in zip(tgt.elts, temps):
                if isinstance(t, ast.Subscript):
                    self.emit(self._buffer_store(t, tmp))
                elif isinstance(t, ast.Name):
                    if t.id in self.buffers:
                        self._unsupported(node, "rebinding a buffer parameter")
                    kw = "" if t.id in self.declared else "var "
                    self.declared.add(t.id)
                    self.emit(f"{kw}{t.id} = {tmp}")
                else:
                    self._unsupported(t, "tuple assignment target")
            return
        if len(node.targets) == 1 and isinstance(node.targets[0], ast.Subscript):
            self.emit(self._buffer_store(node.targets[0], self.expr(node.value)))
            return
        if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
            self._unsupported(
                node,
                "assignment target (names, seq[i] subscripts, and tuples of those; attribute targets like self.x belong in a @moji.jitclass)",
            )
        name = node.targets[0].id
        if name in self.buffers:
            self._unsupported(node, "rebinding a buffer parameter")
        kw = "" if name in self.declared else "var "
        self.declared.add(name)
        self.emit(f"{kw}{name} = {self.expr(node.value)}")

    def _array_index(self, name: str, slice_node) -> str:
        """Flatten a 1-D or 2-D index into a C-contiguous offset."""
        elem, ndim = self.arrays[name]
        if isinstance(slice_node, ast.Tuple):
            idxs = slice_node.elts
        else:
            idxs = [slice_node]
        if len(idxs) != ndim:
            self._unsupported(
                slice_node,
                f"index arity ({len(idxs)}) for {ndim}-D array '{name}' (full indexing only)",
            )
        if ndim == 1:
            return self.expr(idxs[0])
        if ndim == 2:
            return f"({self.expr(idxs[0])}) * {name}_s1 + ({self.expr(idxs[1])})"
        self._unsupported(slice_node, f"{ndim}-D indexing (1-D and 2-D only)")

    def _buffer_store(self, target: ast.Subscript, value_src: str) -> str:
        if not isinstance(target.value, ast.Name):
            self._unsupported(target, "subscript store")
        name = target.value.id
        if self._vec and (name in self.buffers or name in self.arrays):
            if name in self.buffers and name not in self.mutable:
                self._unsupported(
                    target,
                    f"write to read-only '{name}' (bytes and str are immutable; use bytearray)",
                )
            idx = (
                self.expr(target.slice)
                if name in self.buffers
                else self._array_index(name, target.slice)
            )
            return f"{name}_ptr.store({idx}, {value_src})"
        if name in self.buffers:
            if name not in self.mutable:
                self._unsupported(
                    target,
                    f"write to read-only '{name}' (bytes and str are immutable; use bytearray)",
                )
            idx = self.expr(target.slice)
            return f"{name}_ptr[{idx}] = UInt8({value_src})"
        if name in self.arrays:
            elem, _ = self.arrays[name]
            idx = self._array_index(name, target.slice)
            return f"{name}_ptr[{idx}] = {elem}({value_src})"
        self._unsupported(target, "subscript store (buffers and arrays only)")

    def visit_AnnAssign(self, node: ast.AnnAssign):
        if not isinstance(node.target, ast.Name):
            self._unsupported(node, "annotated assignment target")
        if not (isinstance(node.annotation, ast.Name) and node.annotation.id in _ANN_TO_PY):
            self._unsupported(node.annotation, "type annotation")
        name = node.target.id
        mojo_t = _PY_TO_MOJO[_ANN_TO_PY[node.annotation.id]]
        self.declared.add(name)
        init = f" = {self.expr(node.value)}" if node.value is not None else ""
        self.emit(f"var {name}: {mojo_t}{init}")

    def visit_AugAssign(self, node: ast.AugAssign):
        node = self._lower_reducers(node)
        if isinstance(node.target, ast.Subscript):
            load = self.expr(
                ast.Subscript(value=node.target.value, slice=node.target.slice, ctx=ast.Load())
            )
            op = _BINOPS.get(type(node.op)) or self._unsupported(
                node, "operator (kernels support + - * / // % ** << >> & | ^)"
            )
            self.emit(self._buffer_store(node.target, f"{load} {op} ({self.expr(node.value)})"))
            return
        if not isinstance(node.target, ast.Name):
            self._unsupported(node, "augmented assignment target")
        if isinstance(node.op, ast.Div):
            t = node.target.id
            self.emit(f"{t} = {self._div(ast.Name(id=t, ctx=ast.Load()), node.value)}")
            return
        op = _BINOPS.get(type(node.op)) or self._unsupported(
            node, "operator (kernels support + - * / // % ** << >> & | ^)"
        )
        tgt = node.target.id
        if self._vec and tgt in self._vec[2]:
            tgt = f"{tgt}__v"
        self.emit(f"{tgt} {op}= {self.expr(node.value)}")

    def _collect_assigned(self, stmts, out):
        for s in stmts:
            if (
                isinstance(s, ast.Assign)
                and len(s.targets) == 1
                and isinstance(s.targets[0], ast.Name)
            ):
                name = s.targets[0].id
                if name not in out:
                    out[name] = s.value
            elif isinstance(s, (ast.If, ast.While)):
                self._collect_assigned(s.body, out)
                self._collect_assigned(s.orelse, out)
            elif isinstance(s, ast.For):
                self._collect_assigned(s.body, out)

    def _free_names(self, node):
        return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}

    _REDUCERS = {"sum", "min", "max", "any", "all"}

    def _expr_is_floaty(self, e, float_vars=()):
        for n in ast.walk(e):
            if isinstance(n, ast.Constant) and isinstance(n.value, float):
                return True
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
                return True
            if isinstance(n, ast.Attribute):  # math.*
                return True
            if isinstance(n, ast.Name):
                if n.id in float_vars:
                    return True
                t = dict(zip((a.arg for a in self.fn.args.args), self.arg_types)).get(n.id)
                if t is float:
                    return True
                if n.id in self.arrays and self.arrays[n.id][0].startswith("Float"):
                    return True
        return False

    def _lower_reducers(self, stmt):
        """Replace sum/min/max/any/all over a comprehension with a temp,
        emitting the accumulator loop first. Returns the rewritten stmt."""
        outer = self

        class R(ast.NodeTransformer):
            def visit_Call(self, node):
                self.generic_visit(node)
                if not (
                    isinstance(node.func, ast.Name)
                    and node.func.id in outer._REDUCERS
                    and len(node.args) == 1
                    and not node.keywords
                    and isinstance(node.args[0], (ast.GeneratorExp, ast.ListComp))
                ):
                    return node
                comp = node.args[0]
                if len(comp.generators) != 1 or comp.generators[0].is_async:
                    outer._unsupported(
                        node,
                        "nested/async comprehension (one for-clause; nest explicit loops instead)",
                    )
                g = comp.generators[0]
                if len(g.ifs) > 1:
                    outer._unsupported(node, "multiple comprehension filters")
                tmp = f"_rc{outer._tmp_counter}"
                outer._tmp_counter += 1
                outer._emit_reduce(node.func.id, comp.elt, g, tmp, node)
                return ast.copy_location(ast.Name(id=tmp, ctx=ast.Load()), node)

        new = R().visit(stmt)
        ast.fix_missing_locations(new)
        return new

    def _emit_reduce(self, kind, elt, gen, tmp, ctx):
        float_vars = set()
        if (
            isinstance(gen.iter, ast.Name)
            and isinstance(gen.target, ast.Name)
            and gen.iter.id in self.arrays
            and self.arrays[gen.iter.id][0].startswith("Float")
        ):
            float_vars.add(gen.target.id)
        loop_body_stmts = []
        self.declared.add(tmp)
        if kind == "sum":
            zero = "0.0" if self._expr_is_floaty(elt, float_vars) else "0"
            self.emit(f"var {tmp} = {zero}")
        elif kind in ("any", "all"):
            self.emit(f"var {tmp} = {'False' if kind == 'any' else 'True'}")
        else:  # min / max: typed later
            self.declared.add(f"{tmp}_set")
            self.emit(f"var {tmp}_set = False")
            zero = "0.0" if self._expr_is_floaty(elt, float_vars) else "0"
            self.emit(f"var {tmp} = {zero}")
            self.raises = True
        if kind == "sum":
            upd = ast.AugAssign(target=ast.Name(id=tmp, ctx=ast.Store()), op=ast.Add(), value=elt)
            loop_body_stmts = [upd]
        elif kind in ("min", "max"):
            cmp_op = ast.Lt() if kind == "min" else ast.Gt()
            cond = ast.BoolOp(
                op=ast.Or(),
                values=[
                    ast.UnaryOp(op=ast.Not(), operand=ast.Name(id=f"{tmp}_set", ctx=ast.Load())),
                    ast.Compare(
                        left=elt, ops=[cmp_op], comparators=[ast.Name(id=tmp, ctx=ast.Load())]
                    ),
                ],
            )
            loop_body_stmts = [
                ast.If(
                    test=cond,
                    body=[
                        ast.Assign(targets=[ast.Name(id=tmp, ctx=ast.Store())], value=elt),
                        ast.Assign(
                            targets=[ast.Name(id=f"{tmp}_set", ctx=ast.Store())],
                            value=ast.Constant(value=True),
                        ),
                    ],
                    orelse=[],
                )
            ]
        else:  # any / all
            test = elt if kind == "any" else ast.UnaryOp(op=ast.Not(), operand=elt)
            loop_body_stmts = [
                ast.If(
                    test=test,
                    body=[
                        ast.Assign(
                            targets=[ast.Name(id=tmp, ctx=ast.Store())],
                            value=ast.Constant(value=(kind == "any")),
                        ),
                        ast.Break(),
                    ],
                    orelse=[],
                )
            ]
        if gen.ifs:
            loop_body_stmts = [ast.If(test=gen.ifs[0], body=loop_body_stmts, orelse=[])]
        loop = ast.For(target=gen.target, iter=gen.iter, body=loop_body_stmts, orelse=[])
        ast.copy_location(loop, ctx)
        ast.fix_missing_locations(loop)
        self.visit_For(loop)
        if kind in ("min", "max"):
            self.emit(f"if not {tmp}_set:")
            self.emit(f'    raise Error("ValueError: {kind}() arg is an empty sequence")')

    def _hoist_branch_locals(self, node):
        """Mojo scopes `var` to its block; Python scopes assignments to the
        function. Hoist names first assigned inside branch or loop bodies by
        declaring them before the statement with the first assignment's RHS
        (expressions in the subset are pure). Deviation: where Python would
        raise NameError because no branch assigned, the hoisted value holds.
        """
        found: dict = {}
        if isinstance(node, (ast.If, ast.While)):
            self._collect_assigned(node.body, found)
            self._collect_assigned(node.orelse, found)
        elif isinstance(node, ast.For):
            self._collect_assigned(node.body, found)
        for name, rhs in found.items():
            if name in self.declared:
                continue
            if not self._free_names(rhs) <= self.declared:
                continue  # RHS not evaluable here; scoping error will
                # surface from Mojo with our source map
            self.emit(f"var {name} = {self.expr(rhs)}")
            self.declared.add(name)

    _VEC_REDUCE = {ast.Add: ("0", "reduce_add", "+"), ast.Mult: ("1", "reduce_mul", "*")}

    def _stream_elem(self, name):
        if name in self.buffers:
            return "UInt8"
        if name in self.arrays:
            return self.arrays[name][0]
        return None

    def _try_emit_simd(self, node) -> bool:
        if not self.simd:
            return False
        if len(node.iter.args) != 1 or not isinstance(node.target, ast.Name):
            return False
        ivar = node.target.id
        seq = set(self.buffers) | set(self.arrays)
        floats = {n for n in self.arrays if self.arrays[n][0].startswith("Float")}
        v = _analyze_loop(node, ivar, seq, floats)
        if not (v.legal and v.profitable):
            return False
        if v.needs_fastmath and not self.fastmath:
            return False
        if any(op not in self._VEC_REDUCE for _, op in v.reductions):
            return False
        # v1: induction var may appear only inside stream subscript indices
        marked = set()
        elems = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name):
                e = self._stream_elem(sub.value.id)
                if e is None:
                    return False
                elems.add(e)
                for nm in ast.walk(sub.slice):
                    if isinstance(nm, ast.Name) and nm.id == ivar:
                        marked.add(id(nm))
        for nm in ast.walk(node):
            if (
                isinstance(nm, ast.Name)
                and nm.id == ivar
                and id(nm) not in marked
                and nm is not node.target
            ):
                return False
        if len(elems) != 1:
            return False  # mixed element widths: defer
        elem = elems.pop()
        if elem != "Float64" and any(
            isinstance(x, ast.BinOp) and isinstance(x.op, ast.Div) for x in ast.walk(node)
        ):
            return False  # true-division cast games: defer

        self.simd_elems.add(elem)
        W = f"_W_{elem}"
        n_tmp = f"_n_{ivar}"
        self.emit(f"var {n_tmp} = {self.expr(node.iter.args[0])}")
        for name, op in v.reductions:
            ident, _, _ = self._VEC_REDUCE[op]
            self.emit(f"var {name}__v = SIMD[DType.{elem.lower()}, {W}]({ident})")
        self.emit(f"var {ivar} = 0")
        self.declared.add(ivar)
        self.emit(f"while {ivar} + {W} <= {n_tmp}:")
        self._vec = (W, elem, {n for n, _ in v.reductions})
        self._block(node.body)
        self.emit(f"    {ivar} = {ivar} + {W}")
        self._vec = None
        for name, op in v.reductions:
            _, fold, sym = self._VEC_REDUCE[op]
            self.emit(f"{name} = {name} {sym} {name}__v.{fold}()")
        self.emit(f"while {ivar} < {n_tmp}:")
        self._block(node.body)
        self.emit(f"    {ivar} = {ivar} + 1")
        return True

    def visit_For(self, node: ast.For):
        if (
            isinstance(node.iter, ast.Name)
            and (node.iter.id in self.buffers or node.iter.id in self.arrays)
            and isinstance(node.target, ast.Name)
        ):
            seq, var = node.iter.id, node.target.id
            idx = f"_vi{self._tmp_counter}"
            self._tmp_counter += 1
            it = ast.copy_location(ast.Name(id=idx, ctx=ast.Load()), node)
            load = ast.copy_location(
                ast.Subscript(value=ast.Name(id=seq, ctx=ast.Load()), slice=it, ctx=ast.Load()),
                node,
            )
            first = ast.copy_location(
                ast.Assign(targets=[ast.Name(id=var, ctx=ast.Store())], value=load), node
            )
            rng = ast.copy_location(
                ast.Call(
                    func=ast.Name(id="range", ctx=ast.Load()),
                    args=[
                        ast.Call(
                            func=ast.Name(id="len", ctx=ast.Load()),
                            args=[ast.Name(id=seq, ctx=ast.Load())],
                            keywords=[],
                        )
                    ],
                    keywords=[],
                ),
                node,
            )
            lowered = ast.copy_location(
                ast.For(
                    target=ast.Name(id=idx, ctx=ast.Store()),
                    iter=rng,
                    body=[first] + node.body,
                    orelse=[],
                ),
                node,
            )
            ast.fix_missing_locations(lowered)
            self.visit_For(lowered)
            return
        if node.orelse:
            self._unsupported(node, "for-else (restructure with a found-flag variable)")
        if not (
            isinstance(node.iter, ast.Call)
            and isinstance(node.iter.func, ast.Name)
            and node.iter.func.id == "range"
            and 1 <= len(node.iter.args) <= 3
        ):
            self._unsupported(
                node.iter,
                "iterable (kernels iterate range(...) or a bytes/bytearray/array parameter by value; dicts, sets, generators, and zip/enumerate are Python objects and cannot cross the boundary - index with range(len(seq)) instead)",
            )
        if not isinstance(node.target, ast.Name):
            self._unsupported(
                node.target,
                "loop target (a single name; for unpacking like enumerate/zip, index with range(len(seq)) and subscript)",
            )
        if self._try_emit_simd(node):
            return
        args = ", ".join(self.expr(a) for a in node.iter.args)
        self.declared.add(node.target.id)
        self.emit(f"for {node.target.id} in range({args}):")
        self._block(node.body)

    def visit_While(self, node: ast.While):
        if node.orelse:
            self._unsupported(node, "while-else (restructure with a found-flag variable)")
        self._hoist_branch_locals(node)
        self.emit(f"while {self.expr(node.test)}:")
        self._block(node.body)

    def visit_If(self, node: ast.If):
        self._hoist_branch_locals(node)
        self.emit(f"if {self.expr(node.test)}:")
        self._block(node.body)
        orelse = node.orelse
        while len(orelse) == 1 and isinstance(orelse[0], ast.If):
            nxt = orelse[0]
            self.emit(f"elif {self.expr(nxt.test)}:")
            self._block(nxt.body)
            orelse = nxt.orelse
        if orelse:
            self.emit("else:")
            self._block(orelse)

    def visit_Return(self, node: ast.Return):
        node = self._lower_reducers(node)
        if node.value is None:
            self.emit("return")
            return
        ret = self._return_type()
        if isinstance(ret, tuple):
            if not (isinstance(node.value, ast.Tuple) and len(node.value.elts) == len(ret)):
                self._unsupported(
                    node, f"return (a literal {len(ret)}-tuple is required to match the annotation)"
                )
            mojo_t = "Tuple[" + ", ".join(_PY_TO_MOJO[t] for t in ret) + "]"
            elems = []
            for e, t in zip(node.value.elts, ret):
                elems.append(f"{_PY_TO_MOJO[t]}({self.expr(e)})")
            self.emit(f"return {mojo_t}({', '.join(elems)})")
            return
        self.emit(f"return {self.expr(node.value)}")

    def visit_Expr(self, node: ast.Expr):
        self.emit(
            "_ = " + self.expr(node.value)
            if not self._is_print(node.value)
            else self.expr(node.value)
        )

    def visit_Match(self, node: ast.Match):
        subj = f"_ms{self._tmp_counter}"
        self._tmp_counter += 1
        self.emit(f"var {subj} = {self.expr(node.subject)}")
        self.declared.add(subj)
        first = True
        saw_default = False

        def value_cond(pat):
            if (
                isinstance(pat, ast.MatchValue)
                and isinstance(pat.value, ast.Constant)
                and isinstance(pat.value.value, int)
            ):
                return f"{subj} == {pat.value.value}"
            if isinstance(pat, ast.MatchSingleton) and isinstance(pat.value, bool):
                return f"{subj} == {'True' if pat.value else 'False'}"
            if isinstance(pat, ast.MatchOr):
                return " or ".join(f"({value_cond(p)})" for p in pat.patterns)
            self._unsupported(
                pat,
                "match pattern (literal ints, True/False, |-patterns, "
                "captures with guards, and _ are supported)",
            )

        for case in node.cases:
            pat, guard = case.pattern, case.guard
            capture = None
            if isinstance(pat, ast.MatchAs) and pat.pattern is None:
                capture = pat.name  # None for bare _
                cond = None
            else:
                cond = value_cond(pat)
            if guard is not None:
                g = guard
                if capture:  # guard sees the capture name

                    class Sub(ast.NodeTransformer):
                        def visit_Name(self, n):
                            if n.id == capture:
                                return ast.copy_location(ast.Name(id=subj, ctx=ast.Load()), n)
                            return n

                    g = ast.fix_missing_locations(Sub().visit(g))
                gcond = self.expr(g)
                cond = gcond if cond is None else f"({cond}) and ({gcond})"
            if cond is None:  # unconditional: else
                self.emit("else:" if not first else "if True:")
                saw_default = True
            else:
                self.emit(f"{'if' if first else 'elif'} {cond}:")
            first = False
            self.indent += 1
            if capture:
                self.emit(f"var {capture} = {subj}")
                self.declared.add(capture)
            for s in case.body:
                self.visit(s)
            self.indent -= 1
            if saw_default:
                break

    def visit_Raise(self, node: ast.Raise):
        e = node.exc
        if not (
            isinstance(e, ast.Call)
            and isinstance(e.func, ast.Name)
            and e.func.id in _EXC_TYPES
            and len(e.args) == 1
            and isinstance(e.args[0], ast.Constant)
            and isinstance(e.args[0].value, str)
            and not e.keywords
        ):
            self._unsupported(
                node,
                "raise (supported: raise ValueError/TypeError/IndexError/"
                'RuntimeError/ZeroDivisionError("literal message"))',
            )
        self.raises = True
        msg = e.args[0].value.replace('"', '\\"')
        self.emit(f'raise Error("{e.func.id}: {msg}")')

    def visit_Break(self, node):
        self.emit("break")

    def visit_Continue(self, node):
        self.emit("continue")

    def visit_Pass(self, node):
        self.emit("pass")

    def generic_visit(self, node):
        self._unsupported(
            node,
            f"statement ({type(node).__name__}) - kernels compile assignments, if/while/for/match, raise, and return; try/with/import and class or nested-def statements stay in the Python around the call",
        )

    def _block(self, stmts):
        self.indent += 1
        for s in stmts:
            self.visit(s)
        self.indent -= 1

    @staticmethod
    def _is_print(e):
        return isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "print"

    # -- expressions ---------------------------------------------------------

    def expr(self, node: ast.AST) -> str:
        m = getattr(self, f"_e_{type(node).__name__}", None)
        if m is None:
            self._unsupported(
                node,
                f"expression ({type(node).__name__}) - dict/list/set literals, f-strings, and lambdas allocate Python objects, which kernels cannot do; use scalars, moji.local scratch, and byte writes into a bytearray",
            )
        return m(node)

    def _e_Constant(self, node):
        v = node.value
        if isinstance(v, bool):
            return "True" if v else "False"
        if isinstance(v, (int, float)):
            return repr(v)
        self._unsupported(
            node,
            f"constant ({type(v).__name__}) - kernels hold int/float/bool values; string literals would be Python objects, so compare bytes numerically (e.g. buf[i] == 34) or take a str/bytes parameter",
        )

    def _e_ListComp(self, node):
        self._unsupported(
            node,
            "list comprehension (kernels cannot build Python lists; "
            "wrap it in sum()/min()/max()/any()/all(), or write into "
            "a preallocated array)",
        )

    def _e_GeneratorExp(self, node):
        self._unsupported(
            node, "bare generator expression (supported only inside sum()/min()/max()/any()/all())"
        )

    def _e_Name(self, node):
        if node.id in self.buffers or node.id in self.arrays:
            self._unsupported(
                node, f"bare use of '{node.id}' (only indexing, len(), and .shape are supported)"
            )
        if node.id not in self.declared:
            g = self.fn_globals.get(node.id, _MISSING) if self.fn_globals is not None else _MISSING
            if type(g) is bool:
                return "True" if g else "False"
            if type(g) is int and -(2**62) < g < 2**62:
                return str(g)
            if type(g) is float:
                return repr(g)
            self._unsupported(
                node,
                f"name '{node.id}' (only int/float/bool module globals are inlined as constants)",
            )
        return node.id

    def _e_Subscript(self, node):
        # arr.shape[k] with a constant k -> the shape parameter
        if (
            isinstance(node.value, ast.Attribute)
            and isinstance(node.value.value, ast.Name)
            and node.value.value.id in self.arrays
            and node.value.attr == "shape"
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, int)
        ):
            name, k = node.value.value.id, node.slice.value
            if not 0 <= k < self.arrays[name][1]:
                self._unsupported(node, f"shape index {k} for '{name}'")
            return f"{name}_s{k}"
        if not isinstance(node.value, ast.Name):
            self._unsupported(node, "subscript")
        name = node.value.id
        if self._vec and (name in self.buffers or name in self.arrays):
            W = self._vec[0]
            idx = (
                self.expr(node.slice)
                if name in self.buffers
                else self._array_index(name, node.slice)
            )
            return f"{name}_ptr.load[width={W}]({idx})"
        if name in self.buffers:
            return f"Int({name}_ptr[{self.expr(node.slice)}])"
        if name in self.arrays:
            elem = self.arrays[name][0]
            load = f"{name}_ptr[{self._array_index(name, node.slice)}]"
            # Python semantics: an element of an integer array is an int.
            # Coerce integer dtypes to Int so mixed comparisons and
            # arithmetic with literals unify (mirrors byte-buffer loads).
            if elem.startswith(("Int", "UInt")):
                return f"Int({load})"
            return load
        self._unsupported(node, "subscript (buffers and arrays only)")

    def _e_BinOp(self, node):
        if isinstance(node.op, ast.Div):
            return self._div(node.left, node.right)
        op = _BINOPS.get(type(node.op)) or self._unsupported(
            node, "operator (kernels support + - * / // % ** << >> & | ^)"
        )
        return f"({self.expr(node.left)} {op} {self.expr(node.right)})"

    def _div(self, left, right):
        # Python `/` is true division: always float. Make that explicit so
        # int/int keeps CPython semantics instead of Mojo integer division.
        return f"(Float64({self.expr(left)}) / Float64({self.expr(right)}))"

    def _e_UnaryOp(self, node):
        if isinstance(node.op, ast.USub):
            return f"(-{self.expr(node.operand)})"
        if isinstance(node.op, ast.UAdd):
            return self.expr(node.operand)
        if isinstance(node.op, ast.Not):
            return f"(not {self.expr(node.operand)})"
        self._unsupported(node, "unary operator")

    def _e_BoolOp(self, node):
        op = " and " if isinstance(node.op, ast.And) else " or "
        return "(" + op.join(self.expr(v) for v in node.values) + ")"

    def _e_Compare(self, node):
        # a < b < c  ->  (a < b) and (b < c)
        parts, left = [], node.left
        for op, right in zip(node.ops, node.comparators):
            sym = _CMPOPS.get(type(op)) or self._unsupported(
                node,
                "comparison (is/in need object identity or membership; kernels compare with == != < <= > >= or an explicit scan loop)",
            )
            parts.append(f"({self.expr(left)} {sym} {self.expr(right)})")
            left = right
        return "(" + " and ".join(parts) + ")" if len(parts) > 1 else parts[0]

    def _e_IfExp(self, node):
        return f"({self.expr(node.body)} if {self.expr(node.test)} else {self.expr(node.orelse)})"

    def _e_Call(self, node):
        if node.keywords:
            self._unsupported(
                node,
                "keyword arguments in calls (native calls have a fixed positional ABI; pass arguments positionally)",
            )
        f = node.func
        if (
            isinstance(f, ast.Name)
            and f.id == "len"
            and len(node.args) == 1
            and isinstance(node.args[0], ast.Name)
        ):
            n = node.args[0].id
            if n in self.buffers:
                return f"{n}_len"
            if n in self.arrays:
                return f"{n}_s0"
        if (
            isinstance(f, ast.Attribute)
            and isinstance(f.value, ast.Name)
            and f.value.id == "moji"
            and f.attr in ("scan_escape", "copy_bytes")
        ):

            def bufptr(arg, what):
                if not (
                    isinstance(arg, ast.Name)
                    and (
                        arg.id in self.buffers
                        or (arg.id in self.arrays and self.arrays[arg.id][0] == "UInt8")
                    )
                ):
                    self._unsupported(node, f"{what} must be a byte buffer")
                return f"{arg.id}_ptr"

            self.simd_elems.add("UInt8")
            if f.attr == "scan_escape":
                if len(node.args) != 3:
                    self._unsupported(node, "moji.scan_escape(buf, start, end)")
                self.intrinsics.add("scan_escape")
                return (
                    f"_moji_scan_escape({bufptr(node.args[0], 'buf')}, "
                    f"{self.expr(node.args[1])}, "
                    f"{self.expr(node.args[2])})"
                )
            if len(node.args) != 5:
                self._unsupported(node, "moji.copy_bytes(dst, dpos, src, spos, n)")
            self.intrinsics.add("copy_bytes")
            return (
                f"_moji_copy_bytes({bufptr(node.args[0], 'dst')}, "
                f"{self.expr(node.args[1])}, "
                f"{bufptr(node.args[2], 'src')}, "
                f"{self.expr(node.args[3])}, "
                f"{self.expr(node.args[4])})"
            )
        args = ", ".join(self.expr(a) for a in node.args)
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "math":
            if f.attr in _MATH_FNS:
                self.math_imports.add(f.attr)
                return f"{f.attr}({args})"
            self._unsupported(node, f"math.{f.attr}")
        if isinstance(f, ast.Name):
            if f.id in _BUILTIN_CALLS:
                return f"{_BUILTIN_CALLS[f.id]}({args})"
            if f.id == "float":
                return f"Float64({args})"
            if f.id == "int":
                return f"Int({args})"
            if f.id in self.registry:  # jit-to-jit call
                if f.id == self.fn.name:  # self-recursion
                    return f"{self.export_name}({args})"
                helper = self.registry[f.id]
                helper_src, helper_name = helper._as_helper(len(node.args))
                if helper_src not in self.helper_defs:
                    self.helper_defs.append(helper_src)
                return f"{helper_name}({args})"
        self._unsupported(
            node,
            "call target (kernels can only call math.* and other "
            "@moji.jit functions, which inline into the same "
            "compiled module; decorate the callee with @moji.jit)",
        )

    def _e_Attribute(self, node):
        if (
            isinstance(node.value, ast.Name)
            and node.value.id == "math"
            and node.attr in _MATH_CONSTS
        ):
            return _MATH_CONSTS[node.attr]
        self._unsupported(node, "attribute access")


# --------------------------------------------------------------------------
# compiler + cache
# --------------------------------------------------------------------------

_CACHE_DIR = Path(os.environ.get("MOJI_CACHE", Path.home() / ".cache" / "moji"))
_MOJO_BIN = os.environ.get("MOJI_MOJO") or shutil.which("mojo")
_mojo_version: str | None = None

# cheap per-call address extraction for zero-copy buffer passing
_cast, _c_char_p = ctypes.cast, ctypes.c_char_p
_c_void_p, _c_char = ctypes.c_void_p, ctypes.c_char
_addressof = ctypes.addressof


def _bytes_addr(v: bytes) -> int:
    # c_char_p's own storage IS the pointer; read it directly rather than
    # paying ctypes.cast's FFI round trip.
    return _c_void_p.from_buffer(_c_char_p(v)).value


def _bytearray_addr(v: bytearray) -> int:
    return _addressof(_c_char.from_buffer(v))


_ARR_ADDR_CACHE: dict = {}


def _arr_addr(a) -> int:
    """Data address of an ndarray, cached per array object.

    numpy's .ctypes property constructs an interface object on every access
    (~1.2 us); the data pointer is fixed for the array object's lifetime.
    ndarrays are weakref-able but not hashable, so the cache keys by id()
    with a finalizer evicting on collection (which also makes id reuse
    safe). In-place arr.resize (rare, refcheck-guarded) would invalidate
    the cached address; np.resize returns a new object and is safe."""
    key = id(a)
    addr = _ARR_ADDR_CACHE.get(key)
    if addr is None:
        addr = a.ctypes.data
        _ARR_ADDR_CACHE[key] = addr
        weakref.finalize(a, _ARR_ADDR_CACHE.pop, key, None)
    return addr


_pyapi = ctypes.pythonapi
_pyapi.PyUnicode_AsUTF8AndSize.restype = ctypes.c_void_p
_pyapi.PyUnicode_AsUTF8AndSize.argtypes = [ctypes.py_object, ctypes.POINTER(ctypes.c_ssize_t)]


def _str_view(v: str):
    """(utf8 address, byte length) for a str. CPython caches the UTF-8
    representation on the object, so this is zero-copy after first use."""
    n = ctypes.c_ssize_t()
    p = _pyapi.PyUnicode_AsUTF8AndSize(v, ctypes.byref(n))
    return p, n.value


def _map_exception(e: Exception):
    """Trampoline errors arrive as generic Exception with our
    'ValueError: msg' prefix; re-raise the proper builtin class."""
    msg = str(e)
    head, _, rest = msg.partition(": ")
    cls = _EXC_TYPES.get(head)
    if cls is not None:
        raise cls(rest) from None
    raise


def _mojo_version_string() -> str:
    global _mojo_version
    if _mojo_version is None:
        if not _MOJO_BIN:
            raise MojiError("mojo compiler not found: install mojo or set MOJI_MOJO")
        out = subprocess.run([_MOJO_BIN, "--version"], capture_output=True, text=True)
        _mojo_version = out.stdout.strip()
        if not _mojo_version.startswith(TESTED_MOJO):
            import warnings

            warnings.warn(
                f"moji {__version__} was verified against {TESTED_MOJO!r} "
                f"but found {_mojo_version!r}. Run tests/run_all.py before "
                "trusting generated code.",
                stacklevel=3,
            )
    return _mojo_version


_PY_CONVERT = {int: "Int(py={0})", float: "Float64(py={0})", bool: "Bool(py={0})"}


def _render_ext_module(
    kernel_src: str,
    mod_name: str,
    py_name: str,
    kernel_name: str,
    types,
    ret,
    nogil: bool,
    kernel_raises: bool = False,
) -> str:
    """Wrap a typed kernel in a PythonModuleBuilder extension module.

    The wrapper receives PythonObjects, converts scalars natively, and turns
    (address, length) integer pairs into UnsafePointers for buffer args.
    With nogil (the default), the GIL is released for the kernel itself:
    conversions happen under the GIL, the kernel runs without it, and the
    result is boxed after it is retaken. Kernels only touch machine words
    and raw pointers, so this is safe by construction.
    """
    # strip the C-ABI export wrapper; the kernel becomes an internal def
    kernel_src = kernel_src.replace("@export\n", "").replace(' abi("C")', "")

    params, conv, call_args = [], [], []
    for i, t in enumerate(types):
        if t in _BUFFER_TYPES:
            params += [f"a{i}", f"a{i}n"]
            conv.append(f"    var p{i} = a{i}.unsafe_get_as_pointer[DType.uint8]()")
            call_args += [f"p{i}", f"Int(py=a{i}n)"]
        elif _is_array_key(t):
            _, dt = _NP_DTYPES[str(t[1])]
            ndim = t[2]
            params.append(f"a{i}")
            conv.append(f"    var p{i} = a{i}.unsafe_get_as_pointer[DType.{dt}]()")
            call_args.append(f"p{i}")
            for d in range(ndim):
                params.append(f"a{i}s{d}")
                call_args.append(f"Int(py=a{i}s{d})")
        else:
            params.append(f"a{i}")
            conv.append(f"    var v{i} = " + _PY_CONVERT[t].format(f"a{i}"))
            call_args.append(f"v{i}")
    sig = ", ".join(f"{p}: PythonObject" for p in params)
    body_call = f"{kernel_name}({', '.join(call_args)})"

    if isinstance(ret, tuple):
        n = len(ret)
        box = "Python.tuple(" + ", ".join(f"PythonObject(_r[{i}])" for i in range(n)) + ")"
    elif ret is None:
        box = "Python.none()"
    else:
        box = "PythonObject(_r)"
    assign = f"{body_call}" if ret is None else f"var _r = {body_call}"

    lines = list(conv)
    if nogil and kernel_raises:
        lines += [
            '    var _ts = external_call["PyEval_SaveThread", Int]()',
            "    try:",
            f"        {assign}",
            '        external_call["PyEval_RestoreThread", NoneType](_ts)',
            f"        return {box}",
            "    except e:",
            '        external_call["PyEval_RestoreThread", NoneType](_ts)',
            "        raise e^",
        ]
    elif nogil:
        lines += [
            '    var _ts = external_call["PyEval_SaveThread", Int]()',
            f"    {assign}",
            '    external_call["PyEval_RestoreThread", NoneType](_ts)',
            f"    return {box}",
        ]
    else:
        lines += [f"    {assign}", f"    return {box}"]
    body = "\n".join(lines)

    return (
        "from std.ffi import external_call\n"
        "from std.os import abort\n"
        "from std.python import Python, PythonObject\n"
        "from std.python.bindings import PythonModuleBuilder\n\n"
        f"{kernel_src}\n\n"
        f"def _wrap({sig}) raises -> PythonObject:\n"
        f"{body}\n\n\n"
        "@export\n"
        f'def PyInit_{mod_name}() abi("C") -> PythonObject:\n'
        "    try:\n"
        f'        var m = PythonModuleBuilder("{mod_name}")\n'
        f'        m.def_function[_wrap]("{py_name}")\n'
        "        return m.finalize()\n"
        "    except e:\n"
        '        print("moji module init failed:", e)\n'
        "        abort()\n"
    )


def _load_extension(mod_name: str, so_path: Path):
    import importlib.machinery
    import importlib.util

    loader = importlib.machinery.ExtensionFileLoader(mod_name, str(so_path))
    spec = importlib.util.spec_from_loader(mod_name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _compile_shared_lib(mojo_src: str, key: str) -> Path:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    so_path = _CACHE_DIR / f"{key}.so"
    if so_path.exists():
        return so_path  # cross-process cache hit
    src_path = _CACHE_DIR / f"{key}.mojo"
    src_path.write_text(mojo_src)
    proc = subprocess.run(
        [
            _MOJO_BIN,
            "build",
            "--emit",
            "shared-lib",
            str(src_path),
            "-o",
            str(so_path),
            "-Xlinker",
            "-lm",
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        stderr = "\n".join(l for l in proc.stderr.splitlines() if "Crashpad" not in l)
        raise MojiCompileError(mojo_src, stderr)
    return so_path


# --------------------------------------------------------------------------
# dispatcher
# --------------------------------------------------------------------------


class _Dispatcher:
    def __init__(
        self,
        pyfunc,
        nogil: bool = True,
        eager: bool = False,
        simd: bool = True,
        fastmath: bool = False,
    ):
        self.nogil = nogil
        self.simd = simd
        self.fastmath = fastmath
        self.pyfunc = pyfunc
        self.__name__ = pyfunc.__name__
        self.__doc__ = pyfunc.__doc__
        self._sig = inspect.signature(pyfunc)
        try:
            src = textwrap.dedent(inspect.getsource(pyfunc))
        except OSError as e:
            raise MojiError(
                f"{pyfunc.__name__}: source is unavailable (defined in a REPL "
                "or stdin?). moji transpiles source, so the function must "
                "live in a file."
            ) from e
        self._src_lines = src.splitlines()
        self._fn_def = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef))
        self._specializations: dict[tuple, tuple] = {}  # types -> (cfunc, src)
        _REGISTRY[pyfunc.__name__] = self
        self._eager_entry = None
        if eager:
            self._eager_entry = self._compile(self._annotated_types())

    def _annotated_types(self) -> tuple:
        types = []
        for a in self._fn_def.args.args:
            if not (
                isinstance(a.annotation, ast.Name)
                and a.annotation.id in _ANN_TO_PY
                and _ANN_TO_PY[a.annotation.id] is not None
            ):
                raise MojiError(
                    f"{self.__name__}: eager compilation needs every parameter "
                    "annotated (int, float, bool, bytes, bytearray, str; "
                    "numpy arrays have no annotation form yet, use lazy)"
                )
            types.append(_ANN_TO_PY[a.annotation.id])
        return tuple(types)

    # -- public -------------------------------------------------------------

    def __call__(self, *args, **kwargs):
        if kwargs:  # slow path: normalise
            args = tuple(self._sig.bind(*args, **kwargs).arguments.values())
        types = tuple(
            ("nd", v.dtype, v.ndim)  # dtype object: hashable, ~50ns
            if _np is not None and isinstance(v, _np.ndarray)
            else type(v)
            for v in args
        )
        entry = self._specializations.get(types) or self._compile(types)
        return entry[4](*args)  # specialised expander

    @property
    def signatures(self):
        return list(self._specializations)

    def mojo_source(self, *types) -> str:
        """Generated Mojo for a signature (compiles it if needed)."""
        types = types or (self.signatures and self.signatures[-1])
        if not types:
            raise MojiError(
                "no specializations yet; call the function first "
                "or pass argument types, e.g. mojo_source(int)"
            )
        return (self._specializations.get(tuple(types)) or self._compile(tuple(types)))[1]

    # -- internals ----------------------------------------------------------

    def _compile(self, types: tuple):
        for t in types:
            if _is_array_key(t):
                if str(t[1]) not in _NP_DTYPES:
                    raise MojiError(
                        f"{self.__name__}: unsupported array dtype {t[1]} "
                        f"(supported: {', '.join(sorted(_NP_DTYPES))})"
                    )
                if t[2] not in (1, 2):
                    raise MojiError(
                        f"{self.__name__}: {t[2]}-D arrays not supported (1-D and 2-D only)"
                    )
            elif t not in _PY_TO_MOJO and t not in _BUFFER_TYPES:
                name = getattr(t, "__name__", repr(t))
                raise MojiError(
                    f"{self.__name__}: unsupported argument type {name} "
                    "(int, float, bool, bytes, bytearray, numpy arrays)"
                )
        codes = "".join(f"A{t[1]!s}x{t[2]}" if _is_array_key(t) else _TYPECODE[t] for t in types)
        arity = sum(
            (1 + t[2]) if _is_array_key(t) else 2 if t in _BUFFER_TYPES else 1 for t in types
        )
        if arity > 8:
            raise MojiError(
                f"{self.__name__}: this signature needs {arity} extension "
                "parameters; PythonModuleBuilder supports at most 8. Pack "
                "related 1-D arrays into one 2-D array, or group scalars."
            )
        export_name = f"{self.__name__}__{codes or 'v'}"
        tr = _Transpiler(
            self._fn_def,
            types,
            export_name,
            self._src_lines,
            _REGISTRY,
            simd=self.simd,
            fastmath=self.fastmath,
            fn_globals=getattr(self.pyfunc, "__globals__", None),
        )
        kernel_src = tr.build()
        ret = tr._return_type()

        pre_key = hashlib.sha256(
            (
                kernel_src
                + _mojo_version_string()
                + f"nogil={self.nogil},simd={self.simd},"
                + f"fastmath={self.fastmath}"
            ).encode()
        ).hexdigest()[:12]
        mod_name = f"moji_{export_name}_{pre_key}"
        mojo_src = _render_ext_module(
            kernel_src,
            mod_name,
            self.__name__,
            export_name,
            types,
            ret,
            self.nogil,
            kernel_raises=tr.raises,
        )

        so_path = _compile_shared_lib(mojo_src, mod_name)
        mod = _load_extension(mod_name, so_path)
        cfunc = getattr(mod, self.__name__)

        expander = _make_expander(cfunc, types, tr.raises, self.__name__)
        buffer_kinds = tuple(
            ({bytes: 0, bytearray: 1, str: 2}[t])
            if (not _is_array_key(t) and t in _BUFFER_TYPES)
            else None
            for t in types
        )
        has_buffers = any(k is not None for k in buffer_kinds)

        entry = (cfunc, mojo_src, has_buffers, buffer_kinds, expander, tr.raises)
        self._specializations[types] = entry
        return entry

    def _as_helper(self, nargs: int):
        """Render this function as a plain (non-exported) Mojo def so another
        jitted function can call it. Parameter types come from annotations."""
        anns = []
        for a in self._fn_def.args.args:
            if not (isinstance(a.annotation, ast.Name) and a.annotation.id in _ANN_TO_PY):
                raise MojiError(
                    f"{self.__name__}: jit-to-jit callees need parameter "
                    "annotations (int/float/bool)"
                )
            anns.append(_ANN_TO_PY[a.annotation.id])
        tr = _Transpiler(self._fn_def, tuple(anns), self.__name__, self._src_lines, _REGISTRY)
        src = tr.build()
        # drop the @export / abi("C") wrapper: it's an internal callee
        src = src.replace("@export\n", "").replace(' abi("C")', "")
        return src, self.__name__


_REGISTRY: dict[str, _Dispatcher] = {}


_EAGER_DISPATCH: dict = {}


def _make(f, nogil, eager, simd=True, fastmath=False):
    disp = _Dispatcher(f, nogil=nogil, eager=eager, simd=simd, fastmath=fastmath)
    if not eager:
        return disp
    # One known signature: hand back the native call path itself.
    types, entry = next(iter(disp._specializations.items()))
    entry = entry[:5]
    plain = all(not _is_array_key(t) and t not in _BUFFER_TYPES for t in types)
    fast = entry[0] if plain else entry[4]
    if not plain:  # expander is a plain Python function
        fast.__name__ = f.__name__
        fast.__qualname__ = f.__qualname__
        fast.__doc__ = f.__doc__
    _EAGER_DISPATCH[fast] = disp
    return fast


def scan_escape(buf, start: int, end: int) -> int:
    """First index in buf[start:end] needing JSON string escaping
    (\" \\ or a control byte), or end. In kernels this compiles to a
    64-lane SIMD chunk scan; this Python version keeps differential
    testing honest."""
    for j in range(start, end):
        c = buf[j]
        if c == 34 or c == 92 or c < 32:
            return j
    return end


def copy_bytes(dst, dpos: int, src, spos: int, n: int) -> int:
    """dst[dpos:dpos+n] = src[spos:spos+n]; compiles to SIMD block copy."""
    dst[dpos : dpos + n] = src[spos : spos + n]
    return n


def local(elem_type, size: int):
    """Kernel-local scratch array. In a kernel: stack InlineArray, zeroed.
    In plain Python (undecorated / verify / fuzz): a numpy zeros array,
    so differential testing covers kernels that use scratch space."""
    if _np is None:
        raise MojiError("moji.local outside a kernel requires numpy")
    return _np.zeros(size, _np.float64 if elem_type is float else _np.int64)


def info(fn_or_name):
    """Introspection for jitted functions: returns the dispatcher with
    .signatures and .mojo_source(), for lazy and eager functions alike.
    Accepts the callable or its name."""
    if isinstance(fn_or_name, _Dispatcher):
        return fn_or_name
    disp = _EAGER_DISPATCH.get(fn_or_name)
    if disp is not None:
        return disp
    name = fn_or_name if isinstance(fn_or_name, str) else getattr(fn_or_name, "__name__", None)
    d = _REGISTRY.get(name)
    if d is None:
        raise MojiError(f"no jitted function named {name!r}")
    return d


def jit(
    fn=None, *, nogil: bool = True, eager: bool = False, simd: bool = True, fastmath: bool = False
):
    """Numba-style decorator: compile this function with Mojo.

    Default is lazy: each new argument-type signature compiles on first
    call, and the returned object dispatches per signature. With
    eager=True, parameter annotations supply the one signature,
    compilation happens at decoration time, and the decorator returns the
    native call path directly: for scalar signatures that is the raw
    extension function (C-extension call overhead, no Python wrapper), for
    buffer signatures a minimal expander. Eager functions are one
    signature, positional-only; use moji.info(fn) for .mojo_source() and
    .signatures.

    nogil (default True): release the GIL while the kernel runs. Argument
    conversion and result boxing stay under the GIL; the compute does not.
    """
    if fn is None:
        return lambda f: _make(f, nogil, eager, simd, fastmath)
    return _make(fn, nogil, eager, simd, fastmath)


# --------------------------------------------------------------------------
# SIMD candidacy analysis (legality + profitability, no codegen yet)
# --------------------------------------------------------------------------

_REDUCTION_OPS = {ast.Add: "+", ast.Mult: "*", ast.BitXor: "^", ast.BitAnd: "&", ast.BitOr: "|"}
_SIMD_CHEAP_MATH = {"sqrt", "floor", "ceil", "trunc", "fabs"}
_SIMD_SCALARIZING_MATH = _MATH_FNS - _SIMD_CHEAP_MATH


class _LoopVerdict:
    def __init__(self, lineno, header):
        self.lineno = lineno
        self.header = header
        self.legal = True
        self.profitable = True
        self.needs_fastmath = False
        self.reasons = []
        self.reductions = []
        self.streams = 0

    def reject(self, reason):
        self.legal = False
        self.reasons.append(reason)

    def demote(self, reason):
        self.profitable = False
        self.reasons.append(reason)

    def line(self):
        if self.legal and self.profitable:
            tag = "VECTORIZABLE"
            if self.needs_fastmath:
                tag += " with fastmath=True (float reduction reassociates)"
        elif self.legal:
            tag = "legal but not profitable"
        else:
            tag = "NOT vectorizable"
        detail = "; ".join(self.reasons) or (
            f"{self.streams} unit-stride stream(s)"
            + (
                f", reduction over {', '.join(n for n, _ in self.reductions)}"
                if self.reductions
                else ""
            )
        )
        return f"  loop at line {self.lineno} ({self.header}): {tag} [{detail}]"


def _index_kind(idx, ivar):
    """'unit' for i or i+-const, 'invariant' if i absent, else 'complex'.
    A tuple index (2-D) is unit-stride when its last element is unit in
    ivar and every earlier element is invariant (C-contiguous rows)."""
    if isinstance(idx, ast.Tuple):
        if not idx.elts:
            return "complex"
        head_free = all(
            ivar not in {n.id for n in ast.walk(e) if isinstance(n, ast.Name)}
            for e in idx.elts[:-1]
        )
        last = _index_kind(idx.elts[-1], ivar)
        if head_free:
            return last
        return "complex"
    names = {n.id for n in ast.walk(idx) if isinstance(n, ast.Name)}
    if ivar not in names:
        return "invariant"
    if isinstance(idx, ast.Name) and idx.id == ivar:
        return "unit"
    if isinstance(idx, ast.BinOp) and type(idx.op) in (ast.Add, ast.Sub):

        def free_of_ivar(e):
            return ivar not in {n.id for n in ast.walk(e) if isinstance(n, ast.Name)}

        left_is_ivar = isinstance(idx.left, ast.Name) and idx.left.id == ivar
        right_is_ivar = isinstance(idx.right, ast.Name) and idx.right.id == ivar
        if left_is_ivar and free_of_ivar(idx.right):
            return "unit"
        if right_is_ivar and type(idx.op) is ast.Add and free_of_ivar(idx.left):
            return "unit"  # invariant + i: unit stride in i
    return "complex"


def _analyze_loop(loop, ivar, seq_names, float_names):
    v = _LoopVerdict(loop.lineno, f"for {ivar} in range(...)")
    written_this_iter = set()
    body_assigned = {
        s.targets[0].id
        for s in loop.body
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name)
    }
    body_assigned |= {
        s.target.id
        for s in loop.body
        if isinstance(s, ast.AugAssign) and isinstance(s.target, ast.Name)
    }

    def scan_expr(e, v):
        for node in ast.walk(e):
            if (
                isinstance(node, ast.Subscript)
                and isinstance(node.value, ast.Name)
                and node.value.id in seq_names
            ):
                kind = _index_kind(node.slice, ivar)
                if kind == "complex":
                    v.reject(f"gather/complex index into '{node.value.id}' (line {node.lineno})")
                elif kind == "unit":
                    v.streams += 1
            elif isinstance(node, ast.Call):
                f = node.func
                if isinstance(f, ast.Attribute) and f.attr in _SIMD_SCALARIZING_MATH:
                    v.demote(f"math.{f.attr} scalarizes per lane (measured slower than scalar)")
            elif (
                isinstance(node, ast.Name)
                and node.id in body_assigned
                and node.id not in written_this_iter
                and node.id != ivar
            ):
                return node.id  # read of a loop-carried scalar
        return None

    for stmt in loop.body:
        if isinstance(stmt, (ast.If, ast.While, ast.For)):
            v.reject(
                f"control flow in body (line {stmt.lineno}; masked select / inner loops are v2)"
            )
            continue
        if isinstance(stmt, (ast.Break, ast.Continue, ast.Return)):
            v.reject(f"early exit (line {stmt.lineno}; search loops are v2)")
            continue
        if isinstance(stmt, ast.Raise) or (
            isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)
        ):
            v.reject(f"side effect in body (line {stmt.lineno})")
            continue
        if isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name):
            name = stmt.target.id
            names_in_rhs = {n.id for n in ast.walk(stmt.value) if isinstance(n, ast.Name)}
            if type(stmt.op) in _REDUCTION_OPS and name not in names_in_rhs:
                carried = scan_expr(stmt.value, v)
                if carried:
                    v.reject(f"loop-carried scalar '{carried}' (line {stmt.lineno})")
                v.reductions.append((name, type(stmt.op)))
                if name in float_names or True:  # dtype unknown: assume float
                    if type(stmt.op) in (ast.Add, ast.Mult):
                        v.needs_fastmath = True
                written_this_iter.add(name)
                continue
            v.reject(f"unrecognized recurrence on '{name}' (line {stmt.lineno})")
            continue
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            t = stmt.targets[0]
            if isinstance(t, ast.Name):
                names_in_rhs = {n.id for n in ast.walk(stmt.value) if isinstance(n, ast.Name)}
                if t.id in names_in_rhs:
                    v.reject(f"recurrence on '{t.id}' (line {stmt.lineno})")
                    continue
                carried = scan_expr(stmt.value, v)
                if carried:
                    v.reject(f"loop-carried scalar '{carried}' (line {stmt.lineno})")
                written_this_iter.add(t.id)
                continue
            if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name):
                kind = _index_kind(t.slice, ivar)
                if kind != "unit":
                    v.reject(f"store to non-unit index of '{t.value.id}' (line {stmt.lineno})")
                else:
                    v.streams += 1
                carried = scan_expr(stmt.value, v)
                if carried:
                    v.reject(f"loop-carried scalar '{carried}' (line {stmt.lineno})")
                continue
        v.reject(f"unsupported statement (line {stmt.lineno})")
    if v.legal and v.streams == 0 and not v.reductions:
        v.demote("no memory streams or reductions; nothing to vectorize")
    return v


def simd_report(fn_or_name, *types) -> str:
    """Per-loop SIMD candidacy for a jitted function: what would vectorize,
    what needs fastmath=True, and why the rest will not. Analysis only;
    codegen lands separately."""
    d = info(fn_or_name)
    if not types:
        if not d.signatures:
            raise MojiError("no specializations yet; call the function first")
        types = d.signatures[-1]
    seq_names = set()
    float_names = set()
    for a, t in zip(d._fn_def.args.args, types):
        if (not _is_array_key(t) and t in _BUFFER_TYPES) or _is_array_key(t):
            seq_names.add(a.arg)
        if _is_array_key(t) and str(t[1]).startswith("float"):
            float_names.add(a.arg)
    lines = [f"simd report: {d.__name__}{tuple(getattr(t, '__name__', t) for t in types)}"]
    found = False
    for node in ast.walk(d._fn_def):
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name):
            found = True
            loop, ivar = node, node.target.id
            if isinstance(node.iter, ast.Name) and node.iter.id in seq_names:
                # analyze the lowered (indexed) form the emitter compiles
                idx = "_vi_report"
                load = ast.Subscript(
                    value=ast.Name(id=node.iter.id, ctx=ast.Load()),
                    slice=ast.Name(id=idx, ctx=ast.Load()),
                    ctx=ast.Load(),
                )
                first = ast.Assign(targets=[ast.Name(id=ivar, ctx=ast.Store())], value=load)
                loop = ast.For(
                    target=ast.Name(id=idx, ctx=ast.Store()),
                    iter=ast.Call(func=ast.Name(id="range", ctx=ast.Load()), args=[], keywords=[]),
                    body=[first] + node.body,
                    orelse=[],
                )
                ast.copy_location(loop, node)
                ast.fix_missing_locations(loop)
                ivar = idx
            v = _analyze_loop(loop, ivar, seq_names, float_names)
            v.lineno = node.lineno
            lines.append(v.line())
        elif isinstance(node, ast.While):
            found = True
            lines.append(
                f"  loop at line {node.lineno} (while): not analyzed"
                " [only for-range loops are candidates]"
            )
    if not found:
        lines.append("  no loops")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Differential testing: does the jitted function do what the Python does?
# --------------------------------------------------------------------------


def _clone_arg(v):
    if isinstance(v, bytearray):
        return bytearray(v)
    if _np is not None and isinstance(v, _np.ndarray):
        return v.copy()
    return v  # immutables share safely


def _ulp_close(a, b, ulps):
    import math as _m

    if a == b:
        return True
    if _m.isnan(a) or _m.isnan(b):
        return _m.isnan(a) and _m.isnan(b)
    try:
        import struct

        pa = struct.unpack("<q", struct.pack("<d", a))[0]
        pb = struct.unpack("<q", struct.pack("<d", b))[0]
        return abs(pa - pb) <= ulps
    except OverflowError, struct.error:
        return False


def _values_agree(py, jt, ulps=4):
    if isinstance(py, float) or isinstance(jt, float):
        return _ulp_close(float(py), float(jt), ulps)
    if isinstance(py, tuple) and isinstance(jt, tuple):
        return len(py) == len(jt) and all(_values_agree(a, b, ulps) for a, b in zip(py, jt))
    return py == jt


def verify(fn: object, *args: object, ulps: int = 4) -> tuple[bool, str]:
    """Run the original Python and the jitted version on cloned inputs;
    compare returns, raised exceptions, and mutations of buffer/array
    arguments. Floats compare to 4 ulps (strict codegen may FMA-contract);
    fastmath kernels should be compared with looser tolerance by the
    caller. Returns (ok, detail)."""
    d = info(fn)
    py_args = [_clone_arg(a) for a in args]
    jt_args = [_clone_arg(a) for a in args]
    py_exc = jt_exc = py_ret = jt_ret = None
    try:
        py_ret = d.pyfunc(*py_args)
    except Exception as e:
        py_exc = type(e)
    try:
        jt_ret = d(*jt_args) if isinstance(fn, _Dispatcher) else fn(*jt_args)
    except Exception as e:
        jt_exc = type(e)
    if py_exc or jt_exc:
        if py_exc is jt_exc:
            return True, f"both raised {py_exc.__name__}"
        if py_exc is IndexError and jt_exc is None:
            return False, (
                "bounds-contract divergence: Python bounds-checks,"
                " kernels do not (caller must guarantee index"
                " validity; boundscheck=True is roadmap)"
            )
        return False, (
            f"python raised {py_exc and py_exc.__name__}, jit raised {jt_exc and jt_exc.__name__}"
        )
    if not _values_agree(py_ret, jt_ret, ulps):
        note = ""
        if (
            isinstance(py_ret, float)
            and isinstance(jt_ret, float)
            and _ulp_close(py_ret, jt_ret, 4096)
        ):
            note = " [small float ulp-drift: FMA-contraction class]"
        return False, f"returns differ: python {py_ret!r} vs jit {jt_ret!r}" + note
    for k, (pa, ja) in enumerate(zip(py_args, jt_args)):
        if isinstance(pa, bytearray) and pa != ja:
            return False, f"arg {k} (bytearray) mutated differently"
        if _np is not None and isinstance(pa, _np.ndarray):
            same = (
                _np.array_equal(pa, ja)
                if pa.dtype.kind != "f"
                else bool(_np.allclose(pa, ja, rtol=1e-12, atol=0))
            )
            if not same:
                return False, f"arg {k} (ndarray) mutated differently"
    return True, "ok"


def _gen_value(t, rng):
    if _is_array_key(t):
        dt, nd = str(t[1]), t[2]
        shape = (
            (int(rng.integers(0, 48)),)
            if nd == 1
            else (int(rng.integers(1, 8)), int(rng.integers(1, 8)))
        )
        if dt.startswith("float"):
            return (rng.standard_normal(shape) * 10).astype(dt)
        info_ = _np.iinfo(dt)
        lo = max(info_.min, -(10**6))
        hi = min(info_.max, 10**6)
        return rng.integers(lo, hi, shape).astype(dt)
    if t is int:
        return int(rng.integers(-(10**9), 10**9))
    if t is float:
        return float(rng.standard_normal() * rng.choice([1.0, 1e3, 1e-3]))
    if t is bool:
        return bool(rng.integers(0, 2))
    if t is bytes:
        return bytes(rng.integers(0, 256, int(rng.integers(0, 48)), dtype=_np.uint8))
    if t is bytearray:
        return bytearray(rng.integers(0, 256, int(rng.integers(1, 48)), dtype=_np.uint8))
    if t is str:
        n = int(rng.integers(0, 24))
        return "".join(chr(int(c)) for c in rng.integers(32, 127, n))
    raise MojiError(f"fuzz: no generator for {t!r}")


def fuzz(fn, trials=200, seed=0, ulps=4):
    """Differential fuzz: random arguments per the function's latest
    specialization, python vs jit. Ints stay within +-1e9 (the int64
    contract: Python bigints wrap at 64 bits in kernels, by design).
    Returns (failures, trials); failures hold (args, detail).

    Soundness note: fuzz assumes any combination of argument sizes is a
    valid input. Kernels whose contract couples sizes (slot arrays, out
    buffers sized to inputs) must be driven by a hand-written loop over
    verify() with invariant-respecting arguments: an out-of-bounds WRITE
    inside a kernel corrupts the process heap and poisons later trials."""
    if _np is None:
        raise MojiError("fuzz requires numpy")
    d = info(fn)
    if not d.signatures:
        raise MojiError("call the function once so a signature exists")
    types = d.signatures[-1]
    rng = _np.random.default_rng(seed)
    failures = []
    for _ in range(trials):
        args = [_gen_value(t, rng) for t in types]
        ok, detail = verify(fn, *args, ulps=ulps)
        if not ok:
            failures.append((args, detail))
            if len(failures) >= 5:
                break
    return failures, trials


# --------------------------------------------------------------------------
# jitclass: typed fields in unboxed slot arrays, methods compiled as kernels
# --------------------------------------------------------------------------


class _SelfRewriter(ast.NodeTransformer):
    """self.field -> _fi[k] / _ff[k]; drop `self` from the signature."""

    def __init__(self, int_slots, float_slots):
        self.int_slots = int_slots
        self.float_slots = float_slots

    def visit_FunctionDef(self, node):
        node.args.args = node.args.args[1:]  # drop self
        node.args.args.insert(0, ast.arg(arg="_ff"))
        node.args.args.insert(0, ast.arg(arg="_fi"))
        node.decorator_list = []
        self.generic_visit(node)
        return node

    def visit_Attribute(self, node):
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            if node.attr in self.int_slots:
                arr, k = "_fi", self.int_slots[node.attr]
            elif node.attr in self.float_slots:
                arr, k = "_ff", self.float_slots[node.attr]
            else:
                raise MojiError(f"jitclass: 'self.{node.attr}' is not a declared field")
            return ast.copy_location(
                ast.Subscript(
                    value=ast.Name(id=arr, ctx=ast.Load()),
                    slice=ast.Constant(value=k),
                    ctx=node.ctx,
                ),
                node,
            )
        return self.generic_visit(node)


class _SlotProxy:
    """Lets the original __init__ run as plain Python against the slots."""

    def __init__(self, obj):
        object.__setattr__(self, "_o", obj)

    def __setattr__(self, name, value):
        self._o._set_field(name, value)

    def __getattr__(self, name):
        return self._o._get_field(name)


def jitclass(cls):
    """Compile a class: annotated int/float fields live unboxed in slot
    arrays; every method with a return annotation becomes a moji kernel
    (`self.field` rewritten to slot access). __init__ runs as ordinary
    Python. Methods calling other methods are not supported in v1."""
    if _np is None:
        raise MojiError("jitclass requires numpy")
    ann = dict(getattr(cls, "__annotations__", {}))
    int_slots, float_slots = {}, {}
    for name, t in ann.items():
        if t is int or t == "int":
            int_slots[name] = len(int_slots)
        elif t is float or t == "float":
            float_slots[name] = len(float_slots)
        else:
            raise MojiError(f"jitclass: field {name!r} must be int or float (v1)")
    if not ann:
        raise MojiError("jitclass: no annotated fields")

    gen_dir = _CACHE_DIR / "gen"
    gen_dir.mkdir(parents=True, exist_ok=True)
    lines = ["import moji", "import math", "", ""]
    kernel_names = []
    for mname, fn in list(vars(cls).items()):
        if not callable(fn) or mname.startswith("__"):
            continue
        m_src = textwrap.dedent(inspect.getsource(fn))
        tree = ast.parse(m_src)
        tree = _SelfRewriter(int_slots, float_slots).visit(tree)
        ast.fix_missing_locations(tree)
        tree.body[0].name = f"{cls.__name__}_{mname}"
        lines.append("@moji.jit")
        lines.append(ast.unparse(tree))
        lines.append("")
        kernel_names.append((mname, tree.body[0].name))
    mod_path = gen_dir / f"_jc_{cls.__name__}.py"
    mod_path.write_text("\n".join(lines))
    spec = importlib.util.spec_from_file_location(f"_jc_{cls.__name__}", mod_path)
    gen_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen_mod)

    py_init = vars(cls).get("__init__")

    class Wrapped:
        _int_slots = int_slots
        _float_slots = float_slots
        _pyclass = cls
        __name__ = cls.__name__

        def __init__(self, *a, **kw):
            self._fi = _np.zeros(max(len(int_slots), 1), _np.int64)
            self._ff = _np.zeros(max(len(float_slots), 1), _np.float64)
            if py_init is not None:
                py_init(_SlotProxy(self), *a, **kw)

        def _set_field(self, name, value):
            if name in int_slots:
                self._fi[int_slots[name]] = value
            elif name in float_slots:
                self._ff[float_slots[name]] = value
            else:
                raise AttributeError(name)

        def _get_field(self, name):
            if name in int_slots:
                return int(self._fi[int_slots[name]])
            if name in float_slots:
                return float(self._ff[float_slots[name]])
            raise AttributeError(name)

        def __getattr__(self, name):
            if name in int_slots or name in float_slots:
                return self._get_field(name)
            raise AttributeError(name)

    for mname, kname in kernel_names:
        kern = getattr(gen_mod, kname)

        def bind(kern):
            def method(self, *args):
                return kern(self._fi, self._ff, *args)

            return method

        setattr(Wrapped, mname, bind(kern))
    Wrapped.__qualname__ = cls.__qualname__
    return Wrapped


def _make_expander(cfunc, types, raises: bool, fname: str):
    """Signature-specialised argument shuffle around a raw extension fn.
    Used by the dispatcher and by load_bundle (which has no toolchain)."""
    buffer_kinds = tuple(
        ({bytes: 0, bytearray: 1, str: 2}[t])
        if (not _is_array_key(t) and t in _BUFFER_TYPES)
        else None
        for t in types
    )
    names = [f"a{i}" for i in range(len(types))]
    parts, guards = [], []
    for name, kind, t in zip(names, buffer_kinds, types):
        if _is_array_key(t):
            guards.append(
                f"    if not {name}.flags.c_contiguous:\n"
                f"        raise _ME('{fname}: array argument "
                f"must be C-contiguous (use np.ascontiguousarray)')"
            )
            shape = ", ".join(f"{name}.shape[{d}]" for d in range(t[2]))
            parts.append(f"_aa({name}), {shape}")
        elif kind is None:
            parts.append(name)
        elif kind == 0:
            parts.append(f"_ba({name}), len({name})")
        elif kind == 2:
            guards.append(f"    {name}p, {name}n = _sv({name})")
            parts.append(f"{name}p, {name}n")
        else:
            parts.append(f"_ma({name}), len({name})")
    call = f"_cf({', '.join(parts)})"
    if raises:
        ret_lines = f"    try:\n        return {call}\n    except Exception as _e:\n        _mx(_e)"
    else:
        ret_lines = f"    return {call}"
    body = (
        f"def _x({', '.join(names)}):\n" + ("\n".join(guards) + "\n" if guards else "") + ret_lines
    )
    ns = {
        "_cf": cfunc,
        "_ba": _bytes_addr,
        "_ma": _bytearray_addr,
        "_sv": _str_view,
        "_aa": _arr_addr,
        "_ME": MojiError,
        "_mx": _map_exception,
    }
    exec(body, ns)
    return ns["_x"]


# --------------------------------------------------------------------------
# AOT bundling: ship compiled kernels to machines with no Mojo toolchain
# --------------------------------------------------------------------------


def _type_tag(t):
    if _is_array_key(t):
        return ["nd", str(t[1]), t[2]]
    return t.__name__


def _tag_type(tag):
    if isinstance(tag, list):
        return ("nd", _np.dtype(tag[1]), tag[2])
    return {
        "int": int,
        "float": float,
        "bool": bool,
        "bytes": bytes,
        "bytearray": bytearray,
        "str": str,
    }[tag]


def bundle(path):
    """Copy every specialization compiled so far (all registered functions)
    into `path` with a manifest. The result loads on machines without the
    Mojo toolchain via moji.load_bundle(path)."""
    import json
    import shutil

    out = Path(path)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"moji": __version__, "toolchain": _mojo_version_string(), "functions": {}}
    for name, d in _REGISTRY.items():
        entries = []
        for types, entry in d._specializations.items():
            so = _CACHE_DIR / (entry[0].__module__ + ".so")
            shutil.copy2(so, out / so.name)
            entries.append({
                "so": so.name,
                "py_name": d.__name__,
                "types": [_type_tag(t) for t in types],
                "raises": bool(entry[5]) if len(entry) > 5 else False,
            })
        if entries:
            manifest["functions"][name] = entries
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return out


class _BundledFunction:
    def __init__(self, name):
        self.__name__ = name
        self._table = {}

    def _add(self, types, expander):
        self._table[types] = expander

    def __call__(self, *args):
        types = tuple(
            ("nd", v.dtype, v.ndim) if _np is not None and isinstance(v, _np.ndarray) else type(v)
            for v in args
        )
        exp = self._table.get(types)
        if exp is None:
            raise MojiError(
                f"{self.__name__}: no bundled specialization for "
                f"{types!r}; bundles cannot compile (no toolchain)"
            )
        return exp(*args)


def load_bundle(path):
    """Load a moji.bundle directory: returns {name: callable}. Requires no
    Mojo toolchain; nothing here can compile."""
    import importlib.machinery
    import json

    p = Path(path)
    manifest = json.loads((p / "manifest.json").read_text())
    fns = {}
    for name, entries in manifest["functions"].items():
        bf = _BundledFunction(name)
        for e in entries:
            mod_name = Path(e["so"]).stem
            loader = importlib.machinery.ExtensionFileLoader(mod_name, str(p / e["so"]))
            spec = importlib.util.spec_from_loader(mod_name, loader)
            mod = importlib.util.module_from_spec(spec)
            loader.exec_module(mod)
            cfunc = getattr(mod, e["py_name"])
            types = tuple(_tag_type(t) for t in e["types"])
            key = tuple(("nd", _np.dtype(t[1]), t[2]) if _is_array_key(t) else t for t in types)
            bf._add(key, _make_expander(cfunc, types, e["raises"], name))
        fns[name] = bf
    return fns


def explain(fn: object) -> str:
    """Everything an engineer needs to know about a jitted function, in
    one place: specializations and their dispatch class, per-loop SIMD
    verdicts, effects, and the kernel contracts. The front door; the
    sharper tools (simd_report, verify, fuzz, info) are linked from it."""
    d = info(fn)
    lines = [f"moji.explain: {d.__name__}"]
    if not d.signatures:
        lines.append("  not yet compiled - call it once with real arguments to specialise")
        lines.append("  (compilation is per argument-type signature and cached in ~/.cache/moji)")
        return "\n".join(lines)
    lines.append(
        f"  {len(d.signatures)} specialization(s), "
        f"nogil={'on' if d.nogil else 'off'}, "
        f"simd={'on' if d.simd else 'off'}, "
        f"fastmath={'on' if d.fastmath else 'off'}"
    )
    for types in d.signatures:
        entry = d._specializations[types]
        has_buffers = entry[2]
        tags = []
        if not has_buffers and not entry[5]:
            tags.append(
                "eager-capable: jit(eager=True) gives the raw native callable (~0.17us dispatch)"
            )
        elif has_buffers:
            tags.append(
                "buffer/array dispatch ~0.7-1.5us per call; "
                "amortise by moving loops inside the kernel"
            )
        if entry[5]:
            tags.append("raises: wrapped for exception mapping")
        sig = ", ".join(
            (f"ndarray[{t[1]},{t[2]}d]" if _is_array_key(t) else t.__name__) for t in types
        )
        lines.append(f"  ({sig})")
        for t in tags:
            lines.append(f"      {t}")
    rep = simd_report(d)
    for ln in rep.splitlines()[1:]:
        lines.append(" " + ln)
    lines.append(
        "  contracts: kernels do not bounds-check, do not wrap "
        "negative indices, and use 64-bit ints; strict float "
        "codegen may FMA-contract (drift grows with reduction "
        "length)"
    )
    lines.append(
        "  check yourself: moji.verify(fn, *args) runs python "
        "and kernel on cloned inputs; moji.fuzz(fn) hunts "
        "counterexamples; moji.info(fn).mojo_source(*types) "
        "shows generated code"
    )
    return "\n".join(lines)
