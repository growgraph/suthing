"""Read and write files whose format is inferred from the file name.

Supported formats are listed in :class:`FileType`; the extension → format map
is :data:`EXTENSIONS`. Any of them can be compressed with ``.gz``, ``.bz2``,
``.xz`` or ``.zst`` (see :mod:`suthing.fs`).

YAML is parsed and emitted by libyaml when PyYAML was built with it
(:data:`yaml_loader`, :data:`yaml_dumper`), else by PyYAML's pure-Python
classes; both are the safe variants and give the same results. A mapping that
states the same key twice is refused rather than keeping the last value.

JSON and JSON Lines output is standard JSON: a non-finite float (``nan``,
``inf``) is refused with ``ValueError`` instead of being written as the
non-standard ``NaN`` / ``Infinity``.
"""

from __future__ import annotations

import io
import json
import pathlib
import pickle
import warnings
from collections.abc import Hashable, Iterator, Mapping
from enum import Enum
from importlib import resources
from typing import IO, Any

import yaml
from yaml.constructor import ConstructorError
from yaml.representer import RepresenterError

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
from suthing.jsonl import (
    append_jsonl,
    iter_jsonl_stream,
    json_text,
    write_jsonl_stream,
)

_SafeLoader: type[yaml.SafeLoader | yaml.CSafeLoader] = (
    yaml.CSafeLoader if yaml.__with_libyaml__ else yaml.SafeLoader
)
_MERGE_TAG = "tag:yaml.org,2002:merge"


class _UniqueKeyLoader(_SafeLoader):  # ty: ignore[unsupported-base]
    """Safe loader that refuses a mapping stating one key twice.

    Only keys written in the mapping itself count: a key that overrides one
    brought in by a ``<<:`` merge is legal YAML and stays allowed.
    """

    def construct_mapping(self, node: Any, deep: bool = False) -> dict[Any, Any]:
        seen: set[Any] = set()
        for key_node, _ in node.value:
            if key_node.tag == _MERGE_TAG:
                continue
            key = self.construct_object(key_node, deep=True)
            if not isinstance(key, Hashable):
                continue  # refused below, with PyYAML's own message
            if key in seen:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"found duplicate key {key!r}",
                    key_node.start_mark,
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


#: Safe YAML loader class, built on libyaml's ``CSafeLoader`` when available,
#: else on ``SafeLoader``; it also refuses duplicate mapping keys. Use as
#: ``yaml.load(text, Loader=yaml_loader)``.
yaml_loader: type[yaml.SafeLoader | yaml.CSafeLoader] = _UniqueKeyLoader
#: Safe YAML dumper class: libyaml's ``CSafeDumper`` when available, else
#: ``SafeDumper``. Use as ``yaml.dump(data, Dumper=yaml_dumper, ...)``, or
#: subclass it to add representers.
yaml_dumper: type[yaml.SafeDumper | yaml.CSafeDumper] = (
    yaml.CSafeDumper if yaml.__with_libyaml__ else yaml.SafeDumper
)


class FileType(str, Enum):
    """Formats :class:`FileHandle` reads and writes."""

    YAML = "yaml"
    JSON = "json"
    JSONL = "jsonl"
    PICKLE = "pkl"
    CSV = "csv"
    TSV = "tsv"
    TXT = "txt"
    ENV = "env"


#: File extension → format. ``.jsonld`` is JSON-LD, i.e. a JSON document.
EXTENSIONS: dict[str, FileType] = {
    ".yaml": FileType.YAML,
    ".yml": FileType.YAML,
    ".json": FileType.JSON,
    ".jsonld": FileType.JSON,
    ".jsonl": FileType.JSONL,
    ".ndjson": FileType.JSONL,
    ".pkl": FileType.PICKLE,
    ".pickle": FileType.PICKLE,
    ".csv": FileType.CSV,
    ".tsv": FileType.TSV,
    ".txt": FileType.TXT,
    ".md": FileType.TXT,
    ".env": FileType.ENV,
}


def detect_format(path: PathLike) -> tuple[FileType | None, str | None]:
    """Infer the format and compression of *path* from its name.

    Args:
        path: File path or name.

    Returns:
        ``(format, compression)``; ``format`` is ``None`` for an unknown
        extension and ``compression`` is ``None`` for an uncompressed file.
    """
    fmt, compression = split_compression(path)
    return EXTENSIONS.get(fmt), compression


def _resolve(path: PathLike, how: FileType | str | None) -> tuple[FileType, str | None]:
    detected, compression = detect_format(path)
    if how is not None:
        return FileType(how), compression
    if detected is None:
        raise ValueError(
            f"cannot infer the format of {str(path)!r} from its extension;"
            f" pass how=FileType.<X>. Known extensions: {', '.join(EXTENSIONS)}"
        )
    return detected, compression


class _Dumper(yaml_dumper):  # ty: ignore[unsupported-base]
    """Safe YAML dumper that writes tuples as lists and coerces other types."""


def _represent_other(dumper: Any, data: Any) -> yaml.Node:
    converted = to_jsonable(data)
    if type(converted) is type(data):
        raise RepresenterError(
            f"cannot represent an object of type {type(data).__name__}"
        )
    return dumper.represent_data(converted)


_Dumper.add_representer(tuple, _Dumper.represent_list)
_Dumper.add_multi_representer(object, _represent_other)


def _no_kwargs(how: FileType, kwargs: Mapping[str, Any]) -> None:
    if kwargs:
        raise TypeError(
            f"unexpected keyword arguments for {how.name}: {', '.join(kwargs)}"
        )


#: Keyword arguments JSON and JSON Lines writing accept (see :func:`json_text`).
_JSON_OPTIONS = frozenset({"indent", "sort_keys", "ensure_ascii"})
_JSONL_OPTIONS = frozenset({"sort_keys", "ensure_ascii"})


def _only(how: FileType, kwargs: Mapping[str, Any], allowed: frozenset[str]) -> dict:
    unknown = [k for k in kwargs if k not in allowed]
    if unknown:
        raise TypeError(
            f"unexpected keyword arguments for {how.name}: {', '.join(unknown)}"
            f" (accepted: {', '.join(sorted(allowed))})"
        )
    return dict(kwargs)


def _read(stream: IO[bytes], how: FileType, **kwargs: Any) -> Any:
    if how in (FileType.CSV, FileType.TSV):
        import pandas as pd

        if how is FileType.TSV:
            kwargs.setdefault("sep", "\t")
        return pd.read_csv(stream, **kwargs)
    if how is FileType.JSONL:
        return list(iter_jsonl_stream(stream, **kwargs))
    _no_kwargs(how, kwargs)
    if how is FileType.PICKLE:
        return pickle.load(stream)
    if how is FileType.YAML:
        return yaml.load(stream, Loader=yaml_loader)
    if how is FileType.JSON:
        return json.load(stream)
    if how is FileType.TXT:
        return stream.read().decode("utf-8")
    if how is FileType.ENV:
        from dotenv import dotenv_values

        text = io.StringIO(stream.read().decode("utf-8"))
        return {k: v for k, v in dotenv_values(stream=text).items() if v is not None}
    raise AssertionError(f"unhandled format {how}")  # pragma: no cover


#: Formats :meth:`FileHandle.append` can add to.
APPENDABLE: frozenset[FileType] = frozenset(
    {FileType.JSONL, FileType.CSV, FileType.TSV, FileType.TXT}
)


def _env_value(value: Any) -> str:
    text = str(value)
    if text and all(c.isalnum() or c in "._-/:@+,=" for c in text):
        return text
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def _encode(item: Any, how: FileType, **kwargs: Any) -> bytes:
    if how in (FileType.CSV, FileType.TSV):
        import pandas as pd

        if not isinstance(item, (pd.DataFrame, pd.Series)):
            raise TypeError(
                f"{how.name} output needs a pandas DataFrame or Series,"
                f" got {type(item).__name__}"
            )
        if how is FileType.TSV:
            kwargs.setdefault("sep", "\t")
        return item.to_csv(**kwargs).encode("utf-8")
    if how is FileType.JSON:
        options = _only(how, kwargs, _JSON_OPTIONS)
        options.setdefault("indent", 2)
        return (json_text(item, **options) + "\n").encode("utf-8")
    _no_kwargs(how, kwargs)
    if how is FileType.PICKLE:
        return pickle.dumps(item, pickle.HIGHEST_PROTOCOL)
    if how is FileType.YAML:
        text = yaml.dump(item, Dumper=_Dumper, sort_keys=False, allow_unicode=True)
        return text.encode("utf-8")
    if how is FileType.TXT:
        if not isinstance(item, str):
            raise TypeError(f"TXT output needs a str, got {type(item).__name__}")
        return item.encode("utf-8")
    if how is FileType.ENV:
        if not isinstance(item, Mapping):
            raise TypeError(f"ENV output needs a mapping, got {type(item).__name__}")
        lines = [f"{k}={_env_value(v)}\n" for k, v in item.items()]
        return "".join(lines).encode("utf-8")
    raise AssertionError(f"unhandled format {how}")  # pragma: no cover


class FileHandle:
    """Format-aware file I/O: one call to read or write a whole file.

    The format comes from the extension (:data:`EXTENSIONS`) unless ``how`` is
    given, and a compression suffix is handled transparently. An unknown
    extension is an error rather than a guess.

    Formats read to / write from:

    - YAML, JSON (``.jsonld`` too): any YAML/JSON value. YAML loads with
      ``safe_load``; values json cannot serialise go through
      :func:`suthing.to_jsonable`.
    - JSONL: a list of values, one per line. ``strict`` and
      ``require_object`` go to :func:`suthing.iter_jsonl`.
    - CSV, TSV: a pandas ``DataFrame`` (extra keyword arguments go to
      ``read_csv`` / ``to_csv``).
    - TXT: a ``str``.
    - ENV: a ``dict[str, str]``; loading does *not* touch ``os.environ``
      (use :func:`suthing.load_env` for that).
    - PICKLE: any picklable object. Only unpickle files you trust.

    JSONL, CSV/TSV and TXT files can also be appended to (:meth:`append`),
    compressed ones too: an append adds a compressed member and never
    decompresses what is already there.

    Example:
        >>> data = FileHandle.load("config.yaml")
        >>> FileHandle.dump(data, "out/config.json.gz", mkdir=True)
        >>> FileHandle.append([{"event": "done"}], "out/log.jsonl.gz")
    """

    @classmethod
    def load(
        cls,
        path: PathLike | None = None,
        *,
        how: FileType | str | None = None,
        fpath: PathLike | None = None,
        **kwargs: Any,
    ) -> Any:
        """Read a file from disk.

        Args:
            path: File to read; ``~`` is expanded.
            how: Format override; by default inferred from the extension.
            fpath: Deprecated spelling of *path*, kept so code written for
                suthing 0.5 keeps working; emits ``DeprecationWarning``.
            **kwargs: Passed to ``pandas.read_csv`` for CSV/TSV, and to
                :func:`suthing.jsonl.iter_jsonl_stream` (``strict``,
                ``require_object``) for JSONL. Any other format rejects extra
                arguments.

        Returns:
            The parsed contents (see the class docstring for types).

        Raises:
            ValueError: If the format cannot be inferred.
            TypeError: For keyword arguments the format does not take, or
                when neither or both of *path* and *fpath* are given.
        """
        if fpath is not None:
            warnings.warn(
                "FileHandle.load(fpath=...) is deprecated; pass the path positionally",
                DeprecationWarning,
                stacklevel=2,
            )
            if path is not None:
                raise TypeError("pass the path once: positionally or as fpath=")
            path = fpath
        if path is None:
            raise TypeError("FileHandle.load() missing the file path")
        fmt, _ = _resolve(path, how)
        with open_compressed(path, "rb") as stream:
            return _read(stream, fmt, **kwargs)

    @classmethod
    def loads(cls, data: bytes | str, *, how: FileType | str, **kwargs: Any) -> Any:
        """Parse in-memory *data* in the format *how* (uncompressed).

        Args:
            data: The document; ``str`` is encoded as UTF-8.
            how: The format.
            **kwargs: As for :meth:`load`.

        Returns:
            The parsed contents.
        """
        raw = data.encode("utf-8") if isinstance(data, str) else data
        with io.BytesIO(raw) as stream:
            return _read(stream, FileType(how), **kwargs)

    @classmethod
    def dumps(cls, item: Any, *, how: FileType | str, **kwargs: Any) -> bytes:
        """Encode *item* in the format *how* (uncompressed), as :meth:`dump` writes it.

        Args:
            item: Value to encode (see the class docstring for accepted types).
            how: The format.
            **kwargs: As for :meth:`dump`.

        Returns:
            The encoded bytes.
        """
        fmt = FileType(how)
        if fmt is FileType.JSONL:
            buf = io.BytesIO()
            write_jsonl_stream(item, buf, **_only(fmt, kwargs, _JSONL_OPTIONS))
            return buf.getvalue()
        return _encode(item, fmt, **kwargs)

    @classmethod
    def load_resource(
        cls,
        package: str,
        name: str,
        *,
        how: FileType | str | None = None,
        **kwargs: Any,
    ) -> Any:
        """Read a data file shipped inside an importable package.

        Args:
            package: Dotted package name, e.g. ``"mypkg.data"``.
            name: File name relative to the package; may contain ``/``.
            how: Format override; by default inferred from the extension.
            **kwargs: As for :meth:`load`.

        Returns:
            The parsed contents.
        """
        fmt, compression = _resolve(name, how)
        data = resources.files(package).joinpath(name).read_bytes()
        with io.BytesIO(data) as raw:
            if compression is None:
                return _read(raw, fmt, **kwargs)
            with wrap_compressed(raw, compression, "rb") as stream:
                return _read(stream, fmt, **kwargs)

    @classmethod
    def iter(
        cls,
        path: PathLike,
        *,
        how: FileType | str | None = None,
        chunksize: int = 10_000,
        **kwargs: Any,
    ) -> Iterator[Any]:
        """Stream a file instead of loading it whole.

        Args:
            path: File to read.
            how: Format override; by default inferred from the extension.
            chunksize: Rows per ``DataFrame`` chunk for CSV/TSV.
            **kwargs: Passed to ``pandas.read_csv`` for CSV/TSV, and to
                :func:`suthing.jsonl.iter_jsonl_stream` (``strict``,
                ``require_object``) for JSONL.

        Yields:
            JSONL: one value per line. CSV/TSV: ``DataFrame`` chunks.
            TXT: lines without their trailing newline.

        Raises:
            ValueError: For a format that cannot be streamed.
        """
        fmt, _ = _resolve(path, how)
        if fmt not in (FileType.JSONL, FileType.CSV, FileType.TSV, FileType.TXT):
            raise ValueError(f"{fmt.name} files cannot be streamed; use load()")
        with open_compressed(path, "rb") as stream:
            if fmt is FileType.JSONL:
                yield from iter_jsonl_stream(stream, **kwargs)
            elif fmt is FileType.TXT:
                _no_kwargs(fmt, kwargs)
                for raw in stream:
                    yield raw.decode("utf-8").rstrip("\r\n")
            else:
                import pandas as pd

                if fmt is FileType.TSV:
                    kwargs.setdefault("sep", "\t")
                with pd.read_csv(stream, chunksize=chunksize, **kwargs) as reader:
                    yield from reader

    @classmethod
    def dump(
        cls,
        item: Any,
        path: PathLike,
        *,
        how: FileType | str | None = None,
        atomic: bool = True,
        durable: bool = False,
        mkdir: bool = False,
        **kwargs: Any,
    ) -> pathlib.Path:
        """Write *item* to a file, compressing by suffix.

        Args:
            item: Value to write (see the class docstring for accepted types).
            path: Destination; ``~`` is expanded.
            how: Format override; by default inferred from the extension.
            atomic: Replace *path* in one step, so readers never see a
                partial file (see :func:`suthing.fs.atomic_open`).
            durable: ``fsync`` the data and the directory, so the new contents
                survive a crash; needs *atomic*.
            mkdir: Create missing parent directories first.
            **kwargs: Passed to ``DataFrame.to_csv`` for CSV/TSV. JSON takes
                ``indent`` (default 2), ``sort_keys`` and ``ensure_ascii``;
                JSON Lines takes ``sort_keys`` and ``ensure_ascii`` (see
                :func:`suthing.jsonl.json_text`). Any other format rejects
                extra arguments.

        Returns:
            The path written.

        Raises:
            ValueError: If the format cannot be inferred, or *durable* is
                asked for without *atomic*.
            TypeError: If *item* does not fit the format, or for keyword
                arguments the format does not take.
        """
        fmt, compression = _resolve(path, how)
        if durable and not atomic:
            raise ValueError("durable=True needs atomic=True")
        dest = pathlib.Path(path).expanduser()
        if mkdir:
            dest.parent.mkdir(parents=True, exist_ok=True)
        if fmt is FileType.JSONL:
            options = _only(fmt, kwargs, _JSONL_OPTIONS)
            write = lambda stream: write_jsonl_stream(item, stream, **options)
        else:
            # Encode first: a type error must not leave a truncated file behind.
            payload = _encode(item, fmt, **kwargs)
            write = lambda stream: stream.write(payload)

        if not atomic:
            with open_compressed(dest, "wb") as stream:
                write(stream)
            return dest
        with atomic_open(dest, durable=durable) as raw:
            if compression is None:
                write(raw)
            else:
                with wrap_compressed(raw, compression, "wb") as stream:
                    write(stream)
        return dest

    @classmethod
    def append(
        cls,
        item: Any,
        path: PathLike,
        *,
        how: FileType | str | None = None,
        mkdir: bool = False,
        durable: bool = False,
        lock: bool = False,
        **kwargs: Any,
    ) -> int:
        """Add *item* to the end of a file, compressing by suffix.

        Nothing already in the file is read back or rewritten, except the
        first line of a CSV/TSV file, to check the header. A compressed file
        gains complete members, which every reader of that compression reads
        as one stream. A failed append leaves the file as it was (see
        :func:`suthing.fs.append_open`).

        - JSONL: *item* is an iterable of rows (see :func:`suthing.append_jsonl`).
        - CSV/TSV: *item* is a ``DataFrame``. A missing or empty file gets the
          header; otherwise the header ``to_csv`` would write for the same
          arguments must equal the file's first line.
        - TXT: *item* is a ``str``, written as is.

        Args:
            item: What to append.
            path: File to append to; created if missing; ``~`` is expanded.
            how: Format override; by default inferred from the extension.
            mkdir: Create missing parent directories first.
            durable: ``fsync`` before returning.
            lock: Hold an exclusive lock while appending (POSIX), for
                concurrent writers.
            **kwargs: Passed to ``DataFrame.to_csv`` for CSV/TSV (except
                ``header``, which append decides). JSON Lines takes
                ``sort_keys`` and ``ensure_ascii``. Any other format rejects
                extra arguments.

        Returns:
            Rows written (JSONL, CSV/TSV) or characters written (TXT).

        Raises:
            ValueError: For a format that cannot be appended to, or a CSV/TSV
                header that differs from the file's.
            TypeError: If *item* does not fit the format.
        """
        fmt, compression = _resolve(path, how)
        if fmt not in APPENDABLE:
            raise ValueError(
                f"{fmt.name} files cannot be appended to; use dump() to rewrite them"
            )
        options = {"mkdir": mkdir, "durable": durable, "lock": lock}
        if fmt is FileType.JSONL:
            jsonl = _only(fmt, kwargs, _JSONL_OPTIONS)
            return append_jsonl(item, path, **options, **jsonl)
        if fmt is FileType.TXT:
            _no_kwargs(fmt, kwargs)
            payload = _encode(item, fmt)
            with append_open(path, **options) as out:
                out.write(compress(payload, compression))
            return len(item)
        return _append_table(item, path, fmt, compression, options, kwargs)


def _append_table(
    item: Any,
    path: PathLike,
    fmt: FileType,
    compression: str | None,
    options: dict[str, bool],
    kwargs: dict[str, Any],
) -> int:
    import pandas as pd

    if not isinstance(item, pd.DataFrame):
        raise TypeError(
            f"{fmt.name} append needs a pandas DataFrame, got {type(item).__name__}"
        )
    if "header" in kwargs:
        raise TypeError("append decides the header; do not pass header=")
    if fmt is FileType.TSV:
        kwargs.setdefault("sep", "\t")
    header = (item.head(0).to_csv(**kwargs).splitlines() or [""])[0]
    with append_open(path, **options) as out:
        if out.start > 0:
            with open_compressed(out.path, "rb") as stream:
                existing = stream.readline().decode("utf-8").rstrip("\r\n")
            if existing != header:
                raise ValueError(
                    f"{out.path}: the header to append, {header!r}, differs from"
                    f" the file's, {existing!r}"
                )
        text = item.to_csv(header=out.start == 0, **kwargs)
        out.write(compress(text.encode("utf-8"), compression))
    return len(item)
