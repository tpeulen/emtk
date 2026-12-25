"""The desktop backend: WebGPU through ``wgpu-py``.

This module is the **only** place in emtk allowed to name ``wgpu``, and a
guard test enforces that. Everything else reaches the GPU through
:mod:`emtk.gpu.api`, whose surface is deliberately the same as
``wgpu-py``'s -- so this file is almost a pass-through, and the seam cost the
engine nothing at the call sites.

What is left once the constants are excluded (see :mod:`.enums`) is one
function: getting an adapter and a device. Every other GPU call the engine
makes is a *method* on a device, queue, encoder or pass object that this
function ultimately returns, and those are already spelled identically by the
specification -- which is what a second backend will be written against.
"""
from __future__ import annotations

import copy
import re
import sys
import threading
from typing import Optional

__all__ = ["is_available", "request_adapter_sync", "name"]

#: What :func:`emtk.gpu.backend_name` reports for this backend.
name = "native"

#: Held while an adapter is requested: requests at the same time abort the process inside wgpu's
#: EGL code (Linux: ``BadAccess`` in ``wgpuInstanceRequestAdapter``), where nothing can be caught.
_ADAPTER_LOCK = threading.Lock()


def is_available() -> bool:
    """Whether ``wgpu-py`` can be imported.

    Returns
    -------
    bool
        ``True`` if the binding is present. This does **not** mean an adapter
        exists -- a machine with the package and no usable GPU returns ``True``
        here and fails in :func:`request_adapter_sync`, which is the right
        place for it to fail because that is where the error says why.
    """
    try:
        import wgpu  # noqa: F401
    except Exception:
        return False
    return True


def _parse_only_named_types(ffi) -> None:
    """Make *ffi*'s type lookups declare only the typedefs the lookup names.

    To resolve one ``"WGPUExtent3D *"`` cffi has pycparser parse a ``typedef int X;``
    line for *every* typedef of the header. wgpu-py asks for about 70 types before the
    first frame, which made it 0.7-1.2 s of start-up on the UI thread. A typedef the
    source does not mention cannot change how it parses, so those are left out.

    cffi holds its own lock around a parse, and the parser itself is not modified: each
    parse runs on a shallow copy. Without the internals this expects, nothing changes.
    """
    parser = getattr(ffi, "_parser", None)
    original = getattr(type(parser), "_parse", None)
    if original is None or not hasattr(parser, "_declarations") or "_parse" in vars(parser):
        return

    def parse(source):
        view = copy.copy(parser)
        names = set(re.findall(r"\w+", source))
        view._declarations = {key: value for key, value in parser._declarations.items()
                              if key.startswith("typedef ") and key[8:] in names}
        return original(view, source)

    parser._parse = parse


#: The module of wgpu-py that parses wgpu's C header, and the lines of it that do.
_FFI_MODULE = "wgpu.backends.wgpu_native._ffi"
_PARSE_LINES = 'ffi = FFI()\nffi.cdef(get_wgpu_header())\nffi.set_source("wgpu.h", None)\n'


class _ParsedHeaderFinder:
    """Import wgpu-py's ``_ffi`` with its header parsed once per header, not once per process.

    ``_ffi`` hands the 108 KB ``combined_header.h`` to cffi, whose pycparser takes 0.13-0.3 s
    of every start, before the first window can draw. cffi can write the parsed declarations as
    a Python module ("out-of-line ABI mode", :meth:`cffi.FFI.emit_python_code`) that imports in
    8 ms and resolves a type in C. The first import writes that module into
    :func:`emtk._cache.cache_dir`, named after the header's and cffi's hash; every later one runs
    ``_ffi`` with its parse lines replaced by it. Anything unexpected -- another wgpu-py whose
    ``_ffi`` reads differently, an unwritable cache -- imports wgpu-py as it is.
    """

    def find_spec(self, fullname, path, target=None):
        if fullname != _FFI_MODULE:
            return None
        sys.meta_path[:] = [f for f in sys.meta_path if f is not self]  # once
        import importlib.machinery
        import importlib.util

        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec is None or not str(spec.origin or "").endswith(".py"):
            return spec
        try:
            with open(spec.origin, encoding="utf-8") as handle:
                source = handle.read()
        except OSError:
            return spec
        if source.count(_PARSE_LINES) != 1:
            return spec
        loader = _ParsedHeaderLoader(source, spec.origin)
        return importlib.util.spec_from_file_location(fullname, spec.origin, loader=loader)


class _ParsedHeaderLoader:
    def __init__(self, source: str, origin: str) -> None:
        self.source, self.origin = source, origin

    def create_module(self, spec):
        return None

    def exec_module(self, module) -> None:
        cached, path = None, None
        try:
            path = _parsed_header_path(self.source)
            if path.is_file():
                cached = _load_parsed_header(path)
        except Exception:  # noqa: BLE001 - parse the header, as wgpu-py does
            cached = None
        if cached is not None:
            module.__dict__["_emtk_parsed_ffi"] = cached
            code = self.source.replace(_PARSE_LINES, "ffi = _emtk_parsed_ffi\n")
            exec(compile(code, self.origin, "exec"), module.__dict__)
            return
        exec(compile(self.source, self.origin, "exec"), module.__dict__)
        if path is not None:
            _write_parsed_header(module.__dict__.get("ffi"), path)


def _parsed_header_path(source: str):
    """Where the parsed form of the headers *source* reads is kept.

    One ``combined_header.h`` since wgpu-py 0.32, ``webgpu.h`` and ``wgpu.h`` before.
    """
    import hashlib
    import pathlib

    import cffi
    from wgpu._coreutils import get_header_filename

    from .._cache import cache_dir

    names = re.findall(r'get_header_filename\("([^"]+)"\)', source)
    if not names:
        raise LookupError("wgpu-py names no header file")
    digest = hashlib.sha256(cffi.__version__.encode())
    for name in names:
        digest.update(pathlib.Path(get_header_filename(name)).read_bytes())
    return cache_dir() / f"wgpu_header_{digest.hexdigest()[:20]}.py"


def _load_parsed_header(path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(f"_emtk_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ffi


def _write_parsed_header(ffi, path) -> None:
    """``ffi.emit_python_code`` into *path*, atomically; a failure leaves no file."""
    import contextlib
    import io
    import os

    if ffi is None or not hasattr(ffi, "emit_python_code"):
        return
    temporary = path.with_name(f"{path.stem}.{os.getpid()}.tmp.py")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.redirect_stdout(io.StringIO()):  # cffi prints "generating ..."
            ffi.emit_python_code(str(temporary))
        os.replace(temporary, path)
    except Exception:  # noqa: BLE001 - next start parses again
        with contextlib.suppress(OSError):
            temporary.unlink()


def _use_parsed_header() -> None:
    """Install :class:`_ParsedHeaderFinder` unless ``_ffi`` is imported or it is installed."""
    if _FFI_MODULE in sys.modules or any(isinstance(f, _ParsedHeaderFinder) for f in sys.meta_path):
        return
    sys.meta_path.insert(0, _ParsedHeaderFinder())


def request_adapter_sync(power_preference: Optional[str] = "high-performance"):
    """Return a GPU adapter.

    Parameters
    ----------
    power_preference : str, optional
        ``"high-performance"`` or ``"low-power"``. Passed through unchanged.

    Returns
    -------
    object
        A ``GPUAdapter``. Call ``request_device_sync()`` on it for a device.

    Notes
    -----
    Synchronous, matching ``wgpu-py``. A browser's ``requestAdapter`` returns a
    promise instead, so a browser backend has to resolve it before handing the
    device to the engine rather than inside it -- keeping the engine's own code
    free of ``await`` is the reason this function returns an adapter rather
    than taking a callback.

    Threads may call it at the same time: they are served one after the other.
    """
    with _ADAPTER_LOCK:
        _use_parsed_header()
        import wgpu

        try:
            from wgpu.backends.wgpu_native._ffi import ffi
        except ImportError:  # another wgpu-py layout: slower, not broken
            pass
        else:
            _parse_only_named_types(ffi)
        return wgpu.gpu.request_adapter_sync(power_preference=power_preference)
