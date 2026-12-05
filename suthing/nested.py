"""Read a value deep inside JSON-like data by its path."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

_MISSING = object()


def get_path(obj: Any, path: str | Sequence[str | int], default: Any = None) -> Any:
    """The value at *path* in *obj*, or *default* when there is none.

    A string path is split on ``.``; pass a sequence of segments when a key
    itself contains a dot. A mapping is indexed by the segment as given; a list
    or tuple by the segment as an integer. A missing key, an index out of
    range, a segment that is not an integer where a list is, or a scalar
    (``None`` included) along the way all give *default*.

    Args:
        obj: The data.
        path: ``"a.b.0.c"``, or ``["a", "b", 0, "c"]``.
        default: Returned when the path does not resolve.

    Returns:
        The value found, or *default*.

    Example:
        >>> get_path({"a": [{"b": 1}]}, "a.0.b")
        1
        >>> get_path({"a": None}, "a.b", default="-")
        '-'
    """
    segments = path.split(".") if isinstance(path, str) else path
    current = obj
    for segment in segments:
        if isinstance(current, Mapping):
            current = current.get(segment, _MISSING)
        elif isinstance(current, Sequence) and not isinstance(
            current, (str, bytes, bytearray)
        ):
            try:
                current = current[int(segment)]
            except (ValueError, TypeError, IndexError):
                current = _MISSING
        else:
            current = _MISSING
        if current is _MISSING:
            return default
    return current
