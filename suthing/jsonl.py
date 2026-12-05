"""JSON Lines (``.jsonl`` / ``.ndjson``): one JSON value per line.

All functions accept compressed files (``.jsonl.gz`` etc., see :mod:`suthing.fs`).
Blank lines are skipped on read. A compressed file that ends inside a member (an
append cut short by a crash) counts as one bad line at its end: ``strict=False``
keeps every row before it.
"""

from __future__ import annotations

import json
import logging
import pathlib
from collections.abc import Iterable, Iterator
from typing import IO, Any, NamedTuple

from suthing.fs import (
    PathLike,
    append_open,
    atomic_open,
    compress,
    open_compressed,
    split_compression,
    wrap_compressed,
)
from suthing.jsonable import to_jsonable

logger = logging.getLogger(__name__)

#: Uncompressed bytes per compressed member when appending; bounds the memory
#: an append holds, since each member is encoded whole before it is written.
APPEND_MEMBER_BYTES = 8 * 1024 * 1024

_TORN = "the file ends inside a compressed member (a write was cut short)"


class JsonlError(NamedTuple):
    """A line that could not be read.

    Attributes:
        line: 1-based line number.
        message: What was wrong with it.
    """

    line: int
    message: str

    def __str__(self) -> str:
        return f"line {self.line}: {self.message}"


def _parse(
    stream: IO[bytes], *, require_object: bool
) -> Iterator[tuple[int, Any, str | None]]:
    """Yield ``(line_no, value, error)`` for each non-blank line.

    A truncated compressed member ends the stream with one error.
    """
    line_no = 0
    lines = iter(stream)
    while True:
        try:
            raw = next(lines)
        except StopIteration:
            return
        except EOFError:
            yield line_no + 1, None, _TORN
            return
        line_no += 1
        text = raw.strip()
        if not text:
            continue
        try:
            value = json.loads(text)
        except json.JSONDecodeError as e:
            yield line_no, None, f"not valid JSON ({e.msg})"
            continue
        if require_object and not isinstance(value, dict):
            yield line_no, None, f"expected a JSON object, got {type(value).__name__}"
            continue
        yield line_no, value, None


def iter_jsonl_stream(
    stream: IO[bytes], *, strict: bool = True, require_object: bool = False
) -> Iterator[Any]:
    """Parse JSON Lines from an open binary stream; see :func:`iter_jsonl`."""
    for line_no, value, error in _parse(stream, require_object=require_object):
        if error is None:
            yield value
        elif strict:
            raise ValueError(f"line {line_no}: {error}")
        else:
            logger.warning("skipping line %d: %s", line_no, error)


def iter_jsonl(
    path: PathLike, *, strict: bool = True, require_object: bool = False
) -> Iterator[Any]:
    """Stream the values of a JSON Lines file without loading it whole.

    Args:
        path: File to read; may be compressed.
        strict: Raise on a bad line. When ``False``, bad lines are logged at
            WARNING level and skipped, and a torn compressed tail ends the
            stream after the rows before it.
        require_object: Treat any value that is not a JSON object as a bad line.

    Yields:
        One parsed value per non-blank line.

    Raises:
        ValueError: On a bad line when *strict* is set; the message carries the
            line number.
    """
    with open_compressed(path, "rb") as stream:
        yield from iter_jsonl_stream(
            stream, strict=strict, require_object=require_object
        )


def read_jsonl(
    path: PathLike, *, require_object: bool = False
) -> tuple[list[Any], list[JsonlError]]:
    """Read a whole JSON Lines file, collecting bad lines instead of raising.

    Args:
        path: File to read; may be compressed.
        require_object: Treat any value that is not a JSON object as a bad line.

    Returns:
        ``(rows, errors)``: the values that parsed, in file order, and one
        :class:`JsonlError` per line that did not.
    """
    rows: list[Any] = []
    errors: list[JsonlError] = []
    with open_compressed(path, "rb") as stream:
        for line_no, value, error in _parse(stream, require_object=require_object):
            if error is None:
                rows.append(value)
            else:
                errors.append(JsonlError(line_no, error))
    return rows, errors


def json_text(
    obj: Any,
    *,
    indent: int | None = None,
    sort_keys: bool = False,
    ensure_ascii: bool = False,
) -> str:
    """Standard JSON for *obj*, as FileHandle writes it.

    Values json cannot serialise go through :func:`suthing.to_jsonable`.

    Args:
        obj: Value to render.
        indent: Indentation; ``None`` writes one line.
        sort_keys: Write mapping keys in sorted order, so equal values give
            equal text (useful for files people diff).
        ensure_ascii: Escape non-ASCII text as ``\\uXXXX``; by default it is
            written as is.

    Raises:
        ValueError: For a non-finite float (``nan``, ``inf``), which standard
            JSON cannot express; replace them first, e.g. with
            ``to_jsonable(obj, nan=None)``.
    """
    try:
        return json.dumps(
            obj,
            indent=indent,
            sort_keys=sort_keys,
            ensure_ascii=ensure_ascii,
            allow_nan=False,
            default=to_jsonable,
        )
    except ValueError as e:
        if "Out of range float" not in str(e):
            raise
        raise ValueError(
            f"{e}; JSON has no NaN or infinity: replace them first,"
            " e.g. suthing.to_jsonable(value, nan=None)"
        ) from e


def encode_jsonl_row(
    row: Any, *, sort_keys: bool = False, ensure_ascii: bool = False
) -> bytes:
    """Encode one value as a UTF-8 JSON line, newline included (see :func:`json_text`)."""
    text = json_text(row, sort_keys=sort_keys, ensure_ascii=ensure_ascii)
    return (text + "\n").encode("utf-8")


def write_jsonl_stream(
    rows: Iterable[Any],
    stream: IO[bytes],
    *,
    sort_keys: bool = False,
    ensure_ascii: bool = False,
) -> int:
    """Write *rows* to an open binary stream; returns the number written."""
    _check_rows(rows)
    count = 0
    for row in rows:
        stream.write(
            encode_jsonl_row(row, sort_keys=sort_keys, ensure_ascii=ensure_ascii)
        )
        count += 1
    return count


def _check_rows(rows: Any) -> None:
    if isinstance(rows, (str, bytes, dict)):
        raise TypeError(
            f"JSON Lines needs an iterable of rows, got {type(rows).__name__}"
        )


def _ends_without_newline(path: pathlib.Path, size: int) -> bool:
    if size == 0:
        return False
    with open(path, "rb") as f:
        f.seek(size - 1)
        return f.read(1) != b"\n"


def append_jsonl(
    rows: Iterable[Any],
    path: PathLike,
    *,
    mkdir: bool = False,
    durable: bool = False,
    lock: bool = False,
    sort_keys: bool = False,
    ensure_ascii: bool = False,
) -> int:
    """Append *rows* to a JSON Lines file, compressing by suffix.

    Each compressed member is encoded whole before it is written, and a
    failure (a row json cannot encode, a full disk) leaves the file as it was
    (see :func:`suthing.fs.append_open`). A plain file that does not end in a
    newline gets one first, so the new rows never join its last line.

    Args:
        rows: Values to write, one per line; any iterable, consumed once.
        path: File to append to; created if missing.
        mkdir: Create missing parent directories first.
        durable: ``fsync`` before returning.
        lock: Hold an exclusive lock while appending (POSIX), for concurrent
            writers.
        sort_keys: Write mapping keys in sorted order (see :func:`json_text`).
        ensure_ascii: Escape non-ASCII text (see :func:`json_text`).

    Returns:
        The number of rows written.
    """
    _check_rows(rows)
    _, compression = split_compression(path)
    count = 0
    with append_open(path, mkdir=mkdir, durable=durable, lock=lock) as out:
        pending: list[bytes] = []
        size = 0
        if compression is None and _ends_without_newline(out.path, out.start):
            pending.append(b"\n")
        for row in rows:
            line = encode_jsonl_row(row, sort_keys=sort_keys, ensure_ascii=ensure_ascii)
            pending.append(line)
            size += len(line)
            count += 1
            if size >= APPEND_MEMBER_BYTES:
                out.write(compress(b"".join(pending), compression))
                pending, size = [], 0
        if pending:
            out.write(compress(b"".join(pending), compression))
    return count


def write_jsonl(
    rows: Iterable[Any],
    path: PathLike,
    *,
    append: bool = False,
    atomic: bool = True,
    mkdir: bool = False,
    sort_keys: bool = False,
    ensure_ascii: bool = False,
) -> int:
    """Write *rows* as JSON Lines, compressing by suffix.

    Args:
        rows: Values to write, one per line; any iterable, consumed once.
        path: Destination file.
        append: Add to the end of an existing file instead of replacing it
            (see :func:`append_jsonl`).
        atomic: Replace *path* in one step (see :func:`suthing.fs.atomic_open`).
            Ignored when appending.
        mkdir: Create missing parent directories first.
        sort_keys: Write mapping keys in sorted order (see :func:`json_text`).
        ensure_ascii: Escape non-ASCII text (see :func:`json_text`).

    Returns:
        The number of rows written.
    """
    options = {"sort_keys": sort_keys, "ensure_ascii": ensure_ascii}
    if append:
        return append_jsonl(rows, path, mkdir=mkdir, **options)
    dest = pathlib.Path(path).expanduser()
    if mkdir:
        dest.parent.mkdir(parents=True, exist_ok=True)
    if not atomic:
        with open_compressed(dest, "wb") as stream:
            return write_jsonl_stream(rows, stream, **options)
    _, compression = split_compression(dest)
    with atomic_open(dest) as raw:
        if compression is None:
            return write_jsonl_stream(rows, raw, **options)
        with wrap_compressed(raw, compression, "wb") as stream:
            return write_jsonl_stream(rows, stream, **options)
