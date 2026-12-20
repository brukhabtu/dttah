---
kind: intent
author: Bruk Habtu
---
# Intent: The quantity library is an example, not part of dttah

## Problem

"Shouldn't quantities be an example?" dttah is about syntax. The syntax-related code and the
library for managing the units are separate concerns, and today both live inside dttah:
`src/dttah/units/_codec.py` is the syntax and `src/dttah/units/_quantity.py` is the library.

dttah has a package for the syntax changing approach, `suga_suga`, and units and atoms are
plugins for that general framework. But a plugin can only live inside dttah: the framework
keeps a fixed list of them. So the units plugin cannot move out, and neither can the list of
units it carries.

The examples are each their own small pyproject now. The quantity library is not one of them.

## Proposed outcome

- A project other than dttah can supply a suga suga plugin.
- Units is the first such plugin: its syntax and its quantity library live in an example
  project with its own `pyproject.toml`, not in the dttah package.
- dttah itself holds no list of units.
- The example's own modules and tests are written as `100m` and `9.58s` and pass.

## Affected users and systems

- Anyone who writes unit literals with dttah today.
- `src/dttah/suga_suga/`, `src/dttah/units/`, `examples/units/`, their tests and the README.

## Constraints

- The syntax-related code and the library stay separate modules.
- Legal Python is never rewritten.
- Startup stays under 1 ms.
- Atoms keeps working as it does today.

## Open questions

### Q1: How does suga suga find a plugin that another project supplies, without reading installed-package metadata at every startup?

### Q2: Rewritten code reads from a builtin that is bound at startup. When a file runs from cached bytecode, what binds the builtin of a plugin dttah does not know about?

### Q3: Does a file with only a `# coding: units` line still work, when it has no pyproject.toml to name the plugin?

### Q4: If two installed plugins both claim a suffix such as `m`, which one does a file get?
