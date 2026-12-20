---
kind: intent
author: Bruk Habtu
---
# Intent: Legal one-line blocks keep their meaning under the atoms codec

## Problem

The atoms codec promises that legal Python keeps its meaning. The review of pull request #1
found a line of legal Python that it turns into a syntax error:

```python
for x in a,:f = lambda: 1
```

becomes `for x in a,__atoms__.f = lambda: 1`.

The header of a one-line block ends in a trailing comma, and the body has a colon of its own
later on the line. The codec reads the body's colon as the header's, so it takes the header's
real colon for an atom. The review names two kinds of colon that are miscounted this way: a
lambda's, and any colon after a `;`.

The README already lists three shapes of this kind as known gaps (`case [:n] = x`,
`match :int = 1`, `for x in a,:y: int = 1`). The review says more shapes are broken than the
ones listed.

## Proposed outcome

- `for x in a,:f = lambda: 1` compiles to the same thing with and without the atoms codec.
- A one-line block whose header ends in a trailing comma, and whose body has a colon after a
  `;`, compiles to the same thing with and without the atoms codec.
- Every shape of legal Python the codec still misreads is listed in the README.
- Each shape fixed here is a case in the tests that check legal Python keeps its meaning.

## Affected users and systems

- Anyone whose package or tests opt in to the atoms codec, by the coding line or from
  `pyproject.toml`.
- `src/dttah/atoms/_codec.py`, its tests and the README.

## Constraints

- Every atom form that works today still works.
- Over the standard library and the installed packages, the codec's only change is still the slice guard.
- The rewrite still keeps every line on its own line number.

## Open questions

### Q1: Are the three gaps the README already lists in scope, or only the newly found ones?

### Q2: Is a shape that cannot be fixed acceptable if it is documented, as the three are today?
