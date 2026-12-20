# orders

Classifies orders and names each outcome with an atom: `:review`, `:expired`, `:approved`.

It is a project of its own: it depends on dttah and opts in to the `atoms` syntax from its
`pyproject.toml`, so no file here carries a `# coding:` line.

```sh
uv run python -m orders
uv run pytest
```

The opt-in is an entry point, and entry points are read from the installed project. After
changing them, run `uv sync` again.
