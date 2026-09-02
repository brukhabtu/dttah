"""Ratchet for inherited code: lint and type findings may fall, never rise.

    uv run tools/ratchet.py            # fail if any file exceeds its baseline
    uv run tools/ratchet.py --update   # lower baselines to current counts (never raise them)

The baseline lives in tools/ratchet.json as {file: {"ruff": n, "mypy": n}}. Files not listed
are held at zero. Run from the repo root.
"""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

BASELINE = Path(__file__).with_name("ratchet.json")
type Counts = dict[str, dict[str, int]]


def compare(current: Counts, baseline: Counts) -> tuple[str, ...]:
    """Return one line per (file, tool) whose count exceeds its baseline; empty means pass."""
    return tuple(
        f"{file}: {tool} {n} > baseline {baseline.get(file, {}).get(tool, 0)}"
        for file, tools in sorted(current.items())
        for tool, n in sorted(tools.items())
        if n > baseline.get(file, {}).get(tool, 0)
    )


def lowered(current: Counts, baseline: Counts) -> Counts:
    """A baseline that takes the smaller count for every (file, tool), and drops zeros."""
    merged: Counts = {}
    for file in current.keys() | baseline.keys():
        cur, base = current.get(file, {}), baseline.get(file, {})
        kept = {t: min(cur.get(t, 0), base.get(t, 10**9)) for t in cur.keys() | base.keys()}
        if any(kept.values()):
            merged[file] = {t: n for t, n in kept.items() if n}
    return merged


def _ruff() -> Counter[str]:
    out = subprocess.run(
        ["ruff", "check", "src", "tests", "tools", "--output-format", "json"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    return Counter(
        str(Path(f["filename"]).relative_to(Path.cwd())) for f in json.loads(out or "[]")
    )


def _mypy() -> Counter[str]:
    out = subprocess.run(
        ["mypy", "--no-error-summary"], capture_output=True, text=True, check=False
    ).stdout
    return Counter(line.split(":", 1)[0] for line in out.splitlines() if ": error:" in line)


def _current() -> Counts:
    counts: Counts = {}
    for tool, hits in (("ruff", _ruff()), ("mypy", _mypy())):
        for file, n in hits.items():
            counts.setdefault(file, {})[tool] = n
    return counts


def main(argv: list[str]) -> int:
    baseline: Counts = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}
    current = _current()
    if "--update" in argv:
        BASELINE.write_text(json.dumps(lowered(current, baseline), indent=2, sort_keys=True) + "\n")
        print(f"baseline written: {BASELINE}")
        return 0
    failures = compare(current, baseline)
    for line in failures:
        print(line)
    print("ratchet: " + ("ok" if not failures else f"{len(failures)} regression(s)"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
