---
kind: intent
author: Bruk Habtu
---
# Intent: Helper modules are found under pytest however the project path is spelled

## Problem

Under pytest, a helper module in a project that opted in from `pyproject.toml` can be left
untransformed. It then fails with a syntax error on import, which the README says will not
happen.

The review of pull request #1 found this by reading the code. Nobody has reproduced it. It
names two situations:

- The path Python loads the helper from and the path pytest reports as the project's root
  are spelled differently, by a symlink or by letter case. The two are compared as plain text.
- The project sits under the interpreter's own prefix. Everything under the prefix is left
  alone, so the project is too. The review's example is a system Python whose prefix is `/usr`
  with the project at `/usr/src/app`: a `helper.py` containing `:ok` is not rewritten.

## Proposed outcome

- A helper module in a project reached through a symlink is transformed under pytest.
- A helper module in a project whose path differs from pytest's root only by letter case, on
  a filesystem that ignores case, is transformed under pytest.
- A helper module in a project that sits under the interpreter's prefix is transformed under
  pytest.
- Each of the three is a test that fails before the change.

## Affected users and systems

- Anyone who runs pytest in a project that opted in from `pyproject.toml`.
- `src/dttah/_auto.py`, the pytest plugin and their tests.

## Constraints

- Installed packages that did not opt in are never transformed.
- The standard library and dttah itself are never transformed.
- Startup stays under 1 ms.

## Open questions

### Q1: Can either situation be reproduced, and if not, is this still worth doing?
