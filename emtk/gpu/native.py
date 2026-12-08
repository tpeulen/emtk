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
from typing import Optional

__all__ = ["is_available", "request_adapter_sync", "name"]

#: What :func:`emtk.gpu.backend_name` reports for this backend.
name = "native"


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
    """
    import wgpu

    try:
        from wgpu.backends.wgpu_native._ffi import ffi
    except ImportError:  # another wgpu-py layout: slower, not broken
        pass
    else:
        _parse_only_named_types(ffi)
    return wgpu.gpu.request_adapter_sync(power_preference=power_preference)
