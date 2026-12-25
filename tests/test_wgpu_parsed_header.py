"""wgpu-py's header is parsed once and reused, not parsed by every process (emtk.gpu.native)."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

pytest.importorskip("wgpu")
pytest.importorskip("cffi")

PROBE = r"""
import json, sys, time
from emtk.gpu import native
t = time.perf_counter()
native._use_parsed_header()
from wgpu.backends.wgpu_native import _ffi
ms = (time.perf_counter() - t) * 1000
ffi = _ffi.ffi
out = {"parsed": hasattr(ffi, "_parser"), "ms": ms,
       "version": _ffi.lib.wgpuGetVersion() > 0,
       "size": [ffi.sizeof("WGPUExtent3D"), ffi.sizeof("WGPURenderPassColorAttachment")],
       "fields": [name for name, _ in ffi.typeof("WGPUExtent3D").fields],
       "error_level": int(_ffi.lib.WGPULogLevel_Error)}
try:
    adapter = native.request_adapter_sync()
    out["device"] = adapter.request_device_sync() is not None
except Exception as exc:  # no GPU here: the header is still what is tested
    out["device"] = repr(exc)
print("@@" + json.dumps(out))
"""


def _run(cache) -> dict:
    env = dict(os.environ, EMTK_CACHE_DIR=str(cache))
    done = subprocess.run([sys.executable, "-c", PROBE], env=env, capture_output=True,
                          text=True, timeout=120)
    lines = [ln for ln in done.stdout.splitlines() if ln.startswith("@@")]
    assert lines, done.stderr[-2000:]
    return json.loads(lines[-1][2:])


def _known_layout() -> bool:
    """Whether the installed wgpu-py parses its header in the lines emtk replaces."""
    import importlib.util
    import pathlib

    from emtk.gpu import native

    package = pathlib.Path(importlib.util.find_spec("wgpu").origin).parent
    source = package / "backends" / "wgpu_native" / "_ffi.py"
    return source.is_file() and source.read_text(encoding="utf-8").count(native._PARSE_LINES) == 1


def test_the_header_is_parsed_once_and_then_loaded(tmp_path):
    if not _known_layout():
        pytest.skip("another wgpu-py layout (Python 3.10 gets an older one): parsed every time")
    first = _run(tmp_path)
    written = sorted(p.name for p in tmp_path.iterdir())
    assert len(written) == 1 and written[0].startswith("wgpu_header_") and written[0].endswith(".py")
    second = _run(tmp_path)
    assert first["parsed"] and not second["parsed"]   # the second process never ran pycparser
    for key in ("version", "size", "fields", "error_level", "device"):
        assert first[key] == second[key], key
    assert second["fields"] == ["width", "height", "depthOrArrayLayers"]


def test_an_unreadable_cache_imports_wgpu_as_it_is(tmp_path):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("")
    out = _run(blocker)
    assert out["parsed"] and out["version"]
