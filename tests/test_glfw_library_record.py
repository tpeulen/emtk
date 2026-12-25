"""glfw is imported with the library it found last time, without its probing subprocess."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

pytest.importorskip("glfw")

PROBE = r"""
import json, os, subprocess, sys
spawned = []
real = subprocess.Popen.__init__
def counted(self, *a, **k):
    spawned.append(a[0] if a else k.get("args"))
    return real(self, *a, **k)
subprocess.Popen.__init__ = counted
from emtk.native import _import_glfw
_import_glfw()
import glfw
print("@@" + json.dumps({"library": glfw._glfw._name, "spawned": len(spawned),
                         "env": os.environ.get("PYGLFW_LIBRARY")}))
"""


def _run(cache) -> dict:
    env = {k: v for k, v in os.environ.items() if k != "PYGLFW_LIBRARY"}
    env["EMTK_CACHE_DIR"] = str(cache)
    done = subprocess.run([sys.executable, "-c", PROBE], env=env, capture_output=True, text=True,
                          timeout=120)
    lines = [ln for ln in done.stdout.splitlines() if ln.startswith("@@")]
    assert lines, done.stderr[-2000:]
    return json.loads(lines[-1][2:])


def test_the_library_found_once_is_loaded_directly_after(tmp_path):
    first = _run(tmp_path)
    second = _run(tmp_path)
    assert second["library"] == first["library"]
    assert second["spawned"] == 0 and second["env"] is None   # not handed to child processes
    record = json.loads((tmp_path / "glfw_library.json").read_text())
    assert record["library"] == first["library"]


def test_a_stale_record_falls_back_to_the_search(tmp_path):
    first = _run(tmp_path)
    record = tmp_path / "glfw_library.json"
    data = json.loads(record.read_text())
    record.write_text(json.dumps({"key": data["key"], "library": str(tmp_path / "gone.dylib")}))
    assert _run(tmp_path)["library"] == first["library"]
    record.write_text(json.dumps({"key": "another glfw", "library": first["library"]}))
    assert _run(tmp_path)["library"] == first["library"]
