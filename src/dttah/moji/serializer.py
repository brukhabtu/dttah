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

"""moji_serializer: define a model schema in Python, get a compiled
JSON serializer — the router pattern applied to workstream 4.

    ser = Serializer("msg", [("id", int), ("user", str),
                             ("text", str), ("cents", int),
                             ("active", bool)])
    payload = ser.dumps_columns(id=ids, user=users, text=texts,
                                cents=cents, active=flags)

The generator renders one moji-subset kernel per schema: literal key
bytes, digit-loop itoa, bool literals, and a full JSON escaping loop for
strings (\\" \\\\ \\b \\t \\n \\f \\r, \\u00XX for other control bytes).
Byte-exact against json.dumps(..., ensure_ascii=False) and orjson.

Boundary shape (arity ceiling is 8 extension params): every int/bool
column and every string's (start, end) offsets pack into one 2-D int64
`meta` array; all string columns concatenate into one bytes blob. The
kernel signature is always ser(meta, blob, out) -> int.
"""
import importlib.util
import pathlib
import sys

import numpy as np

_ITOA = """
        v = {src}
        if v == 0:
            out[p] = 48
            p += 1
        else:
            if v < 0:
                out[p] = 45
                p += 1
                v = -v
            start = p
            while v > 0:
                out[p] = 48 + v % 10
                v = v // 10
                p += 1
            lo = start
            hi = p - 1
            while lo < hi:
                t = out[lo]
                out[lo] = out[hi]
                out[hi] = t
                lo += 1
                hi -= 1
"""

_ESCAPED_STR = """
        out[p] = 34
        p += 1
        j = {start}
        e = {end}
        while j < e:
            k = moji.scan_escape(blob, j, e)
            moji.copy_bytes(out, p, blob, j, k - j)
            p += k - j
            j = k
            if j < e:
                c = blob[j]
                if c == 34 or c == 92:
                    out[p] = 92
                    out[p + 1] = c
                    p += 2
                elif c == 8:
                    out[p] = 92
                    out[p + 1] = 98
                    p += 2
                elif c == 9:
                    out[p] = 92
                    out[p + 1] = 116
                    p += 2
                elif c == 10:
                    out[p] = 92
                    out[p + 1] = 110
                    p += 2
                elif c == 12:
                    out[p] = 92
                    out[p + 1] = 102
                    p += 2
                elif c == 13:
                    out[p] = 92
                    out[p + 1] = 114
                    p += 2
                else:
                    out[p] = 92
                    out[p + 1] = 117
                    out[p + 2] = 48
                    out[p + 3] = 48
                    h = c // 16
                    if h < 10:
                        out[p + 4] = 48 + h
                    else:
                        out[p + 4] = 87 + h
                    h = c % 16
                    if h < 10:
                        out[p + 5] = 48 + h
                    else:
                        out[p + 5] = 87 + h
                    p += 6
                j += 1
        out[p] = 34
        p += 1
"""


def _lit(byte_string, indent):
    pad = "    " * indent
    lines = [f"{pad}out[p + {k}] = {b}" for k, b in enumerate(byte_string)]
    lines.append(f"{pad}p += {len(byte_string)}")
    return "\n".join(lines)


class Serializer:
    def __init__(self, name, fields):
        self.name = name
        self.fields = fields          # [(name, int|bool|str), ...]
        rows = []                     # meta layout: row index per value
        self.meta_rows = {}
        for fname, ftype in fields:
            if ftype is str:
                self.meta_rows[fname] = (len(rows), len(rows) + 1)
                rows += [f"{fname}.start", f"{fname}.end"]
            else:
                self.meta_rows[fname] = (len(rows),)
                rows.append(fname)
        self.n_meta = len(rows)
        self._build()

    def _generate(self):
        L = ["from dttah import moji", "", "", "@moji.jit",
             f"def ser_{self.name}(meta, blob: bytes, out: bytearray)"
             " -> int:",
             "    n = meta.shape[1]",
             "    out[0] = 91",
             "    p = 1",
             "    for r in range(n):",
             "        if r > 0:",
             "            out[p] = 44",
             "            p += 1"]
        first = True
        for fname, ftype in self.fields:
            key = (b"{" if first else b",") + b'"%s":' % fname.encode()
            first = False
            L.append(_lit(key, 2))
            rows = self.meta_rows[fname]
            if ftype is str:
                L.append(_ESCAPED_STR.format(
                    start=f"meta[{rows[0]}, r]",
                    end=f"meta[{rows[1]}, r]").rstrip())
            elif ftype is bool:
                L += [f"        if meta[{rows[0]}, r] != 0:",
                      _lit(b"true", 3),
                      "        else:",
                      _lit(b"false", 3)]
            else:
                L.append(_ITOA.format(src=f"meta[{rows[0]}, r]").rstrip())
        L += ["        out[p] = 125",
              "        p += 1",
              "    out[p] = 93",
              "    return p + 1"]
        return "\n".join(L) + "\n"

    def _build(self):
        workdir = pathlib.Path(__file__).parent
        path = workdir / f"_ser_{self.name}.py"
        path.write_text(self._generate())
        spec = importlib.util.spec_from_file_location(f"_ser_{self.name}",
                                                      path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self._kernel = getattr(mod, f"ser_{self.name}")

    # ------------- request-time API -------------

    def pack(self, **cols):
        """Flatten columns into (meta, blob). String columns may be lists of
        str or (blob_bytes, offsets_2xN) pairs already in Arrow-ish form."""
        n = None
        blob_parts, meta_rows = [], [None] * self.n_meta
        base = 0
        for fname, ftype in self.fields:
            col = cols[fname]
            if ftype is str:
                s_row, e_row = self.meta_rows[fname]
                if isinstance(col, tuple):
                    data, offs = col
                    starts, ends = offs[0] + base, offs[1] + base
                else:
                    data = "".join(col).encode()
                    lens = np.fromiter((len(s.encode()) for s in col),
                                       np.int64, len(col))
                    ends = np.cumsum(lens) + base
                    starts = ends - lens
                blob_parts.append(data)
                base += len(data)
                meta_rows[s_row], meta_rows[e_row] = starts, ends
                n = len(starts)
            else:
                row, = self.meta_rows[fname]
                arr = np.asarray(col, dtype=np.int64)
                meta_rows[row] = arr
                n = len(arr)
        meta = np.empty((self.n_meta, n), np.int64)
        for k, row in enumerate(meta_rows):
            meta[k] = row
        return meta, b"".join(blob_parts)

    def dumps_meta(self, meta, blob, out=None):
        """The kernel-speed path: columns already packed."""
        if out is None:
            out = bytearray(64 + meta.shape[1] * 64 + 6 * len(blob))
        length = self._kernel(meta, blob, out)
        return bytes(out[:length])

    def dumps_columns(self, **cols):
        meta, blob = self.pack(**cols)
        return self.dumps_meta(meta, blob)
