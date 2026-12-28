"""Every form of a program drawn by two versions of emtk: which fields moved or got narrower.

A change to the layout of forms can pass every test and still turn a panel of two columns into one
somewhere in a program. This draws each ``*.view.json`` below the given folders at eight widths,
without its model, with the emtk of this checkout and with an older one, and compares the box of
every field::

    git worktree add ../emtk-before v0.1.60
    python tools/compare_forms.py ../emtk-before ~/src/program [more folders ...]

It ends with 1 when a field is narrower, on another line or gone. A field that only got wider or
moved sideways is counted, not listed. Sections of a type that the program itself registers are not
drawn here: look at those in the program.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIDTHS = (220, 260, 300, 350, 420, 500, 640, 800)


class _NoModel:
    """Every attribute of a model that is not there is empty."""

    def __getattr__(self, name: str) -> None:
        if name.startswith("__"):
            raise AttributeError(name)


def boxes(folders: list[str]) -> dict[str, dict[str, list[float]]]:
    """The box of every field, by ``"file at width"`` and the name of the field."""
    import emtk
    from emtk.testing import RecordingPainter
    from emtk.view_form import FormState, draw_form

    found = {}
    for folder in folders:
        for path in sorted(Path(folder).rglob("*.view.json")):
            spec = json.loads(path.read_text(encoding="utf-8"))
            for width in WIDTHS:
                state, box = FormState(), (0, 0, width, 4000)
                with emtk.frame(RecordingPainter(), box):
                    emtk.begin("form", box)
                    draw_form(spec, _NoModel(), state)
                    emtk.end()
                found[f"{path} at {width}"] = {k: [round(v, 1) for v in r] for k, r in state.rects.items() if r}
    return found


def changes(before: dict, after: dict) -> tuple[list[str], int]:
    """What got worse, one line each, and how many fields only got wider or moved sideways."""
    worse, other = [], 0
    for form, fields in before.items():
        for name, old in fields.items():
            new = after.get(form, {}).get(name)
            if new is None:
                worse.append(f"{form}: {name} is gone")
            elif new[2] < old[2] - 1.0:
                worse.append(f"{form}: {name} is {new[2]:g} px wide, was {old[2]:g}")
            elif abs(new[1] - old[1]) > 1.0:
                worse.append(f"{form}: {name} is on another line, {new[1] - old[1]:+g} px")
            elif new != old:
                other += 1
    return worse, other


def _drawn_by(emtk_folder: Path, folders: list[str]) -> dict:
    env = dict(os.environ, PYTHONPATH=str(emtk_folder), PYTHONUTF8="1")
    run = subprocess.run([sys.executable, __file__, "--boxes", *folders], env=env, check=True,
                         stdout=subprocess.PIPE, encoding="utf-8")
    return json.loads(run.stdout)


def main(arguments: list[str]) -> int:
    if arguments[:1] == ["--boxes"]:
        logging.disable(logging.WARNING)  # one line for every section type of the program itself
        json.dump(boxes(arguments[1:]), sys.stdout)
        return 0
    if len(arguments) < 2:
        print(__doc__)
        return 2
    folders = [str(Path(folder).resolve()) for folder in arguments[1:]]
    before, after = _drawn_by(Path(arguments[0]).resolve(), folders), _drawn_by(ROOT, folders)
    worse, other = changes(before, after)
    print(*worse, sep="\n")
    print(f"{sum(map(len, before.values()))} fields in {len(before)} drawings: {len(worse)} worse, "
          f"{other} wider or moved sideways")
    return 1 if worse else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
