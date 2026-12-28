"""Values of a ``view.json``, read with an error that says which section and key is wrong.

A form is written by hand. ``float() argument must be a string or a real number, not 'list'``
from inside a layout function does not lead back to the line of the file that caused it.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

__all__: list[str] = []


def where(spec: Mapping) -> str:
    """How an error names *spec*: ``value 'gain'``, ``column 'tau'``."""
    kind = str(spec.get("type") or "").lower()
    name = next((str(spec[k]) for k in ("attr", "key", "name", "source", "label", "title") if spec.get(k)), "")
    return f"{kind or 'entry'} {name!r}" if name else (f"a {kind!r} section" if kind else "the form")


def fail(spec: Mapping, key: str, wanted: str) -> ValueError:
    text = repr(spec.get(key))
    return ValueError(f"{where(spec)}: {key!r} must be {wanted}, not {text if len(text) < 60 else text[:57] + '...'}")


def number(spec: Mapping, key: str, default: float = 0.0) -> float:
    """``spec[key]`` as a finite number; *default* for a key that is missing or empty."""
    value: Any = spec.get(key)
    if value is None or value is False or value == "":
        return default
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise fail(spec, key, "a number") from None
    if not math.isfinite(result):
        raise fail(spec, key, "a finite number")
    return result


def entries(spec: Mapping, key: str) -> list:
    """``spec[key]`` as a list of objects (buttons, items, columns); ``[]`` when it is missing."""
    value: Any = spec.get(key)
    if not value:
        return []
    if not isinstance(value, (list, tuple)) or not all(isinstance(entry, Mapping) for entry in value):
        raise fail(spec, key, "a list of objects")
    return list(value)


def text(spec: Mapping, key: str) -> str:
    """``spec[key]`` as a name; ``""`` when it is missing."""
    value: Any = spec.get(key)
    if not value:
        return ""
    if not isinstance(value, str):
        raise fail(spec, key, "a text")
    return value
