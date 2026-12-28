"""Every text file the program reads or writes names its encoding.

Without one Python takes the encoding of the system: UTF-8 on macOS and Linux, a code page on
Windows. There a file with "Å", "τ" or "χ²" could not be written, and one written elsewhere was
read as "Ã…". The tests did not see it, as they run in Python's UTF-8 mode.

The same holds for the output of another program: it is read as UTF-8, or at least with
``errors="replace"``, so that one letter in another code page does not end the reading.
"""

from __future__ import annotations

import ast
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
#: Calls named ``open`` that open something else than a text file
OTHER = {
    "webbrowser",
    "Image",
    "PILImage",
    "tarfile",
    "wave",
    "os",
    "zipfile",
    "fits",
    "mrcfile",
    "urllib",
}


def _mode(call: ast.Call, position: int) -> str | None:
    """The mode of an ``open`` call; None when it is not a literal."""
    node: ast.expr | None = call.args[position] if len(call.args) > position else None
    for keyword in call.keywords:
        if keyword.arg == "mode":
            node = keyword.value
    if node is None:
        return "r"
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def unnamed(source: str) -> list[ast.Call]:
    """The calls that leave the encoding to the system."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or any(
            k.arg in ("encoding", None) for k in node.keywords
        ):
            continue
        name = (
            node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        )
        if name == "read_text":
            bad = not node.args
        elif name == "write_text":
            bad = len(node.args) < 2
        elif name == "open" and isinstance(node.func, ast.Name):
            mode = _mode(node, 1)
            bad = bool(node.args) and len(node.args) < 4 and mode is not None and "b" not in mode
        elif name in ("open", "fdopen"):
            owner = getattr(node.func.value, "id", "")
            mode = _mode(node, 0 if name == "open" else 1)
            if owner in OTHER and name == "open" or mode is None or not set(mode) <= set("rwxabt+"):
                continue
            bad = "b" not in mode and (name == "fdopen" or bool(node.args))
        elif name in ("Popen", "run", "check_output"):
            given = {k.arg for k in node.keywords}
            bad = "text" in given and "errors" not in given
        elif name == "savetxt":  # the numbers are ASCII, a header need not be
            bad = any(k.arg == "header" for k in node.keywords)
        elif name in ("NamedTemporaryFile", "TemporaryFile"):
            mode = _mode(node, 0)
            bad = mode not in ("r", None) and "b" not in mode
        else:
            continue
        if bad:
            found.append(node)
    return found


def test_the_check_sees_what_it_is_for():
    source = (
        "open(p)\nopen(p, 'w')\nopen(p, 'rb')\nopen(p, encoding='utf-8')\np.read_text()\n"
        "p.write_text('x')\np.write_text('x', encoding='utf-8')\np.open('w')\nzipfile.open('a')\n"
        "tempfile.NamedTemporaryFile('w')\ntempfile.NamedTemporaryFile()\n"
        "np.savetxt(p, x, header='τ')\nnp.savetxt(p, x)\n"
        "subprocess.run(c, text=True)\nsubprocess.run(c, text=True, errors='replace')\n"
    )
    assert sorted(call.lineno for call in unnamed(source)) == [1, 2, 5, 6, 8, 10, 12, 14]


def test_every_text_file_names_its_encoding():
    offenders = []
    for folder in ("emtk", "tools", "docs", "examples"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            name = path.relative_to(ROOT).as_posix()
            if name.startswith("docs/_build"):
                continue
            offenders += [f"{name}:{c.lineno}" for c in unnamed(path.read_text(encoding="utf-8"))]
    assert not offenders, f'{len(offenders)} without encoding="utf-8":\n' + "\n".join(offenders)


def test_a_layout_with_greek_window_names_survives_any_code_page(tmp_path):
    """Read back in a process whose own encoding is a Windows code page."""
    code = (
        "import sys, emtk.docking as d\n"
        "states = {'τ / ns': {'open': True}, 'Å': {'open': False}}\n"
        "assert d.save_states(states, sys.argv[1]) and d.load_states(sys.argv[1]) == states\n"
        "from emtk import im_widgets as w\n"
        "w.save_ini_settings_to_memory = lambda: '[Window][τ / ns]\\nPos=1,2\\nSize=3,4\\n'\n"
        "seen = []\n"
        "w.load_ini_settings_from_memory = seen.append\n"
        "w.save_ini_settings_to_disk(sys.argv[2]); w.load_ini_settings_from_disk(sys.argv[2])\n"
        "assert 'τ / ns' in seen[0]\n"
    )
    env = {**os.environ, "PYTHONUTF8": "0", "LC_ALL": "C", "PYTHONCOERCECLOCALE": "0",
           "PYTHONIOENCODING": "utf-8"}
    script = tmp_path / "probe.py"
    script.write_text(code, encoding="utf-8")
    env["PYTHONPATH"] = str(ROOT)
    done = subprocess.run([sys.executable, str(script), str(tmp_path / "l.json"),
                           str(tmp_path / "w.ini")], env=env, capture_output=True, text=True,
                          errors="replace", timeout=120)
    assert done.returncode == 0, done.stderr
