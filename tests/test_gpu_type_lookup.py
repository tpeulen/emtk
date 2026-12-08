"""``_parse_only_named_types`` makes cffi's type lookups cheaper, not different."""
from __future__ import annotations

import pytest

from emtk.gpu.native import _parse_only_named_types

cffi = pytest.importorskip("cffi")

HEADER = """
typedef uint32_t Flags;
typedef struct Inner { Flags flags; size_t n; } Inner;
typedef struct Outer { Inner inner; const Inner *next; } Outer;
typedef void (*Callback)(Outer const *o, void *data);
struct Plain { int x; };
"""


def _ffi(fast: bool):
    ffi = cffi.FFI()
    ffi.cdef(HEADER)
    if fast:
        _parse_only_named_types(ffi)
        assert "_parse" in vars(ffi._parser)
    return ffi


def test_every_lookup_gives_the_same_type():
    plain, fast = _ffi(False), _ffi(True)
    for name in ("Flags", "Outer *", "Inner[3]", "const Outer * const *", "Callback", "struct Plain *",
                 "uint64_t[]", "void(*)(Outer const *, void *)"):
        assert str(fast.typeof(name)) == str(plain.typeof(name))
    assert fast.sizeof("Outer") == plain.sizeof("Outer")
    assert fast.new("Outer *").inner.n == 0


def test_an_unknown_type_is_still_an_error_and_later_declarations_are_seen():
    ffi = _ffi(True)
    with pytest.raises(Exception, match="Missing"):
        ffi.typeof("Missing *")
    ffi.cdef("typedef struct { Inner a; } Later;")
    assert ffi.sizeof("Later") == ffi.sizeof("Inner")


def test_something_that_is_not_an_ffi_is_left_alone():
    _parse_only_named_types(object())
