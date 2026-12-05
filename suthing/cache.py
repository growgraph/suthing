"""A directory of JSON values, one file per key."""

from __future__ import annotations

import json
import pathlib
import re
from collections.abc import Iterator
from typing import Any

from suthing.fs import PathLike, atomic_write
from suthing.jsonl import json_text

_KEY = re.compile(r"[A-Za-z0-9_-]+")


class JsonDiskCache:
    """Store JSON values on disk under keys the caller computes.

    Each value is one file, ``<root>/<key[:fanout]>/<key>.json``, written
    atomically, so a reader never sees a partial entry and concurrent writers
    of one key leave one complete value. suthing never derives a key: compute
    it the way the cache has always been keyed (for a new cache,
    :func:`suthing.stable_hash` of the request is a good choice), so entries
    written before stay valid.

    Example:
        >>> cache = JsonDiskCache("~/.cache/myapp/llm")
        >>> key = stable_hash(request)
        >>> if (answer := cache.get(key)) is None:
        ...     answer = ask(request)
        ...     cache.set(key, answer)
    """

    def __init__(
        self,
        root: PathLike,
        *,
        fanout: int = 2,
        sort_keys: bool = False,
        indent: int | None = None,
    ) -> None:
        """Open (or start) a cache under *root*; nothing is created yet.

        Args:
            root: Directory holding the entries; ``~`` is expanded.
            fanout: Characters of the key that name the subdirectory, so no
                directory grows too large; ``0`` keeps every entry in *root*.
            sort_keys: Write mapping keys in sorted order.
            indent: Indentation of the stored JSON; ``None`` writes one line.
        """
        if fanout < 0:
            raise ValueError(f"fanout must be >= 0, got {fanout}")
        self.root = pathlib.Path(root).expanduser()
        self.fanout = fanout
        self._sort_keys = sort_keys
        self._indent = indent

    def path(self, key: str) -> pathlib.Path:
        """Where the entry for *key* lives.

        Raises:
            ValueError: For a key outside ``[A-Za-z0-9_-]+``, which could
                name a path outside the cache.
        """
        if not _KEY.fullmatch(key):
            raise ValueError(f"cache key must match [A-Za-z0-9_-]+, got {key!r}")
        shard = key[: self.fanout] if self.fanout else ""
        return self.root / shard / f"{key}.json"

    def get(self, key: str, default: Any = None) -> Any:
        """The stored value, or *default* when there is no entry for *key*."""
        try:
            text = self.path(key).read_text(encoding="utf-8")
        except FileNotFoundError:
            return default
        return json.loads(text)

    def set(self, key: str, value: Any) -> None:
        """Store *value* (anything :func:`suthing.jsonl.json_text` accepts)."""
        text = json_text(value, sort_keys=self._sort_keys, indent=self._indent)
        atomic_write(self.path(key), text + "\n", mkdir=True)

    def delete(self, key: str) -> None:
        """Remove the entry for *key*, if any."""
        self.path(key).unlink(missing_ok=True)

    def __contains__(self, key: str) -> bool:
        return self.path(key).is_file()

    def __iter__(self) -> Iterator[str]:
        """Every key with an entry, in no particular order."""
        if not self.root.is_dir():
            return
        pattern = "*/*.json" if self.fanout else "*.json"
        for entry in self.root.glob(pattern):
            if _KEY.fullmatch(entry.stem):
                yield entry.stem
