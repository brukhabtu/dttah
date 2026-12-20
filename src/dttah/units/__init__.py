"""`# coding: units` — `100m` and `9.58s` as quantities with their dimensions attached.

The quantity type and the unit table are `dttah.units._quantity`; the `__units__` builtin the
rewritten code reads units from is `dttah.units._namespace`; the codec that rewrites `100m` to
`(100*__units__.m)` is `dttah.units._codec`. Nothing here is meant to be imported by hand: put
the coding line on a file, or declare the package, and write `100m`.
"""
