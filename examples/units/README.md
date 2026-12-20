# sprint

Works out running paces with quantities written as literals: `100m`, `9.58s`, `42.195km`.

It is a project of its own: it depends on dttah and opts in to the `units` syntax from its
`pyproject.toml`, so no file here carries a `# coding:` line.

```sh
uv run python -m sprint
uv run pytest
```

The opt-in is an entry point, and entry points are read from the installed project. After
changing them, run `uv sync` again.
