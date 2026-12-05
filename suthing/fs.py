"""File-system primitives: path expansion, transparent compression, atomic writes
and safe appends.

Compression is chosen from the file name: ``.gz``, ``.bz2`` and ``.xz`` use the
standard library; ``.zst`` needs the optional ``zstandard`` package
(``pip install suthing[zstd]``). A compressed file may hold several members
(frames, for zstd) one after another, as appending produces; every reader here
reads them all as one stream.
"""

from __future__ import annotations

import bz2
import contextlib
import errno
import gzip
import io
import lzma
import os
import pathlib
import tempfile
import time
from collections.abc import Callable, Generator
from importlib import import_module
from typing import IO, Any, cast

try:
    import fcntl
except ImportError:  # pragma: no cover - not POSIX
    fcntl = None

PathLike = str | os.PathLike[str]

#: Opens a (de)compressing stream over a file object. The stream must not close
#: the file object, so a member can be written into a buffer and read back.
Opener = Callable[[Any, str], IO[bytes]]


def _gzip_open(fileobj: Any, mode: str) -> IO[bytes]:
    return cast(IO[bytes], gzip.GzipFile(fileobj=fileobj, mode=mode))


def _bz2_open(fileobj: Any, mode: str) -> IO[bytes]:
    # BZ2File types its mode as a literal; open_compressed has validated it.
    return cast(IO[bytes], bz2.BZ2File(fileobj, cast(Any, mode)))


def _xz_open(fileobj: Any, mode: str) -> IO[bytes]:
    return cast(IO[bytes], lzma.LZMAFile(fileobj, mode))


def _zstd_open(fileobj: Any, mode: str) -> IO[bytes]:
    try:
        zstandard = import_module("zstandard")
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError(
            ".zst files need the optional 'zstandard' package:"
            " pip install 'suthing[zstd]'"
        ) from e
    if mode == "rb":
        reader = zstandard.ZstdDecompressor().stream_reader(
            fileobj, read_across_frames=True, closefd=False
        )
        # The zstandard reader has no readline(); buffering it restores line
        # iteration, which the JSONL and TXT readers rely on.
        return cast(IO[bytes], io.BufferedReader(reader))
    return cast(
        IO[bytes], zstandard.ZstdCompressor().stream_writer(fileobj, closefd=False)
    )


#: Compression suffix → function opening a binary stream over a file object.
COMPRESSORS: dict[str, Opener] = {
    ".gz": _gzip_open,
    ".bz2": _bz2_open,
    ".xz": _xz_open,
    ".zst": _zstd_open,
}


def expand_path(path: PathLike) -> pathlib.Path:
    """Expand ``~`` and make *path* absolute, resolving symlinks.

    Args:
        path: Path as a string or path-like object.

    Returns:
        The resolved absolute path.
    """
    return pathlib.Path(path).expanduser().resolve()


def split_compression(path: PathLike) -> tuple[str, str | None]:
    """Split a file name into its format suffix and compression suffix.

    The format suffix is the last extension once any compression suffix is
    removed. A dotfile such as ``.env`` counts as its own suffix.

    Args:
        path: File path or name.

    Returns:
        ``(format_suffix, compression_suffix)``, lower-cased; ``format_suffix``
        is ``""`` when there is none and ``compression_suffix`` is ``None`` for
        an uncompressed name.

    Example:
        >>> split_compression("data/rows.jsonl.gz")
        ('.jsonl', '.gz')
        >>> split_compression("config/.env")
        ('.env', None)
    """
    name = pathlib.PurePath(path).name.lower()
    compression = None
    for suffix in COMPRESSORS:
        if name.endswith(suffix) and len(name) > len(suffix):
            compression = suffix
            name = name[: -len(suffix)]
            break
    fmt = pathlib.PurePath(name).suffix
    if not fmt and name.startswith(".") and name.count(".") == 1:
        fmt = name
    return fmt, compression


@contextlib.contextmanager
def open_compressed(
    path: PathLike, mode: str = "rb"
) -> Generator[IO[bytes], None, None]:
    """Open *path* as a binary stream, decompressing or compressing by suffix.

    Args:
        path: File to open; ``~`` is expanded.
        mode: One of ``"rb"``, ``"wb"``, ``"ab"``.

    Yields:
        A binary file object.

    Raises:
        ValueError: If *mode* is not a binary read/write/append mode.
    """
    if mode not in ("rb", "wb", "ab"):
        raise ValueError(f"mode must be 'rb', 'wb' or 'ab', got {mode!r}")
    p = pathlib.Path(path).expanduser()
    _, compression = split_compression(p)
    with open(p, mode) as raw:
        if compression is None:
            yield raw
        else:
            with wrap_compressed(raw, compression, mode) as stream:
                yield stream


def wrap_compressed(fileobj: IO[bytes], compression: str, mode: str) -> IO[bytes]:
    """Wrap an open binary file object in a (de)compressing stream.

    Args:
        fileobj: Underlying binary file object.
        compression: A key of :data:`COMPRESSORS`, e.g. ``".gz"``.
        mode: ``"rb"``, ``"wb"`` or ``"ab"``.

    Returns:
        A binary stream over *fileobj*; close it before closing *fileobj* so
        compressed trailers get flushed.
    """
    return COMPRESSORS[compression](fileobj, mode)


def compress(data: bytes, compression: str | None) -> bytes:
    """*data* as one complete compressed member (unchanged when *compression* is ``None``).

    Args:
        data: Uncompressed bytes.
        compression: A key of :data:`COMPRESSORS`, or ``None``.

    Returns:
        Bytes that decompress to *data* on their own, and also when appended
        to a file of the same compression.
    """
    if compression is None:
        return data
    buf = io.BytesIO()
    with wrap_compressed(buf, compression, "wb") as stream:
        stream.write(data)
    return buf.getvalue()


def _fsync_dir(directory: pathlib.Path) -> None:
    """Make a rename or a new file in *directory* survive a crash.

    POSIX only: Windows cannot open a directory for fsync, and NTFS journals
    the entry itself. A file system that cannot sync a directory (``EINVAL``)
    is skipped; any other error is raised.
    """
    if os.name == "nt":  # pragma: no cover - POSIX test runners
        return
    fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    except OSError as e:
        if e.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise
    finally:
        os.close(fd)


def _default_file_mode() -> int:
    # os.umask is the only portable way to read the umask: set it and restore it.
    umask = os.umask(0)
    os.umask(umask)
    return 0o666 & ~umask


@contextlib.contextmanager
def atomic_open(
    path: PathLike,
    *,
    mkdir: bool = False,
    durable: bool = False,
    exclusive: bool = False,
    permissions: int | None = None,
) -> Generator[IO[bytes], None, None]:
    """Open a binary stream whose contents replace *path* only on success.

    Data goes to a temporary file in the same directory, which is moved over
    *path* with :func:`os.replace` when the block exits without an exception.
    Readers therefore see either the old file or the complete new one, and
    concurrent writers never interleave (the last one to finish wins). On an
    exception the temporary file is removed and *path* is left untouched.

    The new file keeps the permissions of the file it replaces, or gets the
    usual ``0o666 & ~umask`` if *path* did not exist, unless *permissions* is
    given.

    Args:
        path: Destination file; ``~`` is expanded.
        mkdir: Create missing parent directories first.
        durable: ``fsync`` the data before the rename and the directory
            after it, so the new contents survive a crash, not just a
            concurrent reader.
        exclusive: Create *path* only if it does not exist: the temporary file
            is hard-linked into place, which fails when the name is taken, so
            of several concurrent creators exactly one wins. Needs a file
            system with hard links.
        permissions: Mode bits for the file (e.g. ``0o600``), instead of
            keeping the old file's.

    Yields:
        A binary file object to write to.

    Raises:
        FileExistsError: With *exclusive*, when *path* exists; nothing is
            written.
    """
    dest = pathlib.Path(path).expanduser()
    if mkdir:
        dest.parent.mkdir(parents=True, exist_ok=True)
    if permissions is not None:
        mode = permissions
    else:
        try:
            mode = dest.stat().st_mode & 0o7777
        except FileNotFoundError:
            mode = _default_file_mode()
    fd, tmp_name = tempfile.mkstemp(
        dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp"
    )
    tmp = pathlib.Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            yield f
            f.flush()
            if durable:
                os.fsync(f.fileno())
        os.chmod(tmp, mode)
        if exclusive:
            os.link(tmp, dest)
            tmp.unlink()
        else:
            os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    if durable:
        _fsync_dir(dest.parent)


def atomic_write(
    path: PathLike,
    data: bytes | str,
    *,
    encoding: str = "utf-8",
    mkdir: bool = False,
    durable: bool = False,
    exclusive: bool = False,
    permissions: int | None = None,
) -> pathlib.Path:
    """Write *data* to *path* atomically (see :func:`atomic_open`).

    The data is written as-is: a ``.gz`` name is not compressed. Use
    :meth:`suthing.FileHandle.dump` for format- and compression-aware writes.

    Args:
        path: Destination file.
        data: Bytes, or text encoded with *encoding*.
        encoding: Encoding for text data.
        mkdir: Create missing parent directories first.
        durable: ``fsync`` the data and the directory (see :func:`atomic_open`).
        exclusive: Create *path* only if it does not exist (see
            :func:`atomic_open`).
        permissions: Mode bits for the file, instead of keeping the old file's.

    Returns:
        The destination path.

    Raises:
        FileExistsError: With *exclusive*, when *path* exists.
    """
    payload = data.encode(encoding) if isinstance(data, str) else data
    dest = pathlib.Path(path).expanduser()
    with atomic_open(
        dest,
        mkdir=mkdir,
        durable=durable,
        exclusive=exclusive,
        permissions=permissions,
    ) as f:
        f.write(payload)
    return dest


@contextlib.contextmanager
def file_lock(
    path: PathLike,
    *,
    timeout: float | None = None,
    mkdir: bool = False,
    poll: float = 0.05,
) -> Generator[pathlib.Path, None, None]:
    """Hold an exclusive lock on *path* for the duration of the block.

    The lock is an ``flock`` on *path* itself (created if missing, never
    removed, since removing a lock file races with the next taker). It is
    advisory: it orders code that takes the same lock, and it holds across
    processes and between threads of one process, because each call opens
    its own file description. It is released when the block exits, also on an
    exception or when the process dies.

    Args:
        path: The lock file, typically ``<something>.lock`` beside the data it
            guards; ``~`` is expanded.
        timeout: Seconds to wait for the lock; ``None`` waits as long as it
            takes, ``0`` tries once.
        mkdir: Create missing parent directories first.
        poll: Seconds between attempts while waiting with a *timeout*.

    Yields:
        The lock file's path.

    Raises:
        TimeoutError: The lock was not free within *timeout*.
        NotImplementedError: On a platform without ``fcntl`` (not POSIX).
    """
    if fcntl is None:  # pragma: no cover - not POSIX
        raise NotImplementedError("file_lock needs fcntl.flock (POSIX)")
    lock_path = pathlib.Path(path).expanduser()
    if mkdir:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o666)
    try:
        if timeout is None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        else:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            f"{lock_path} is locked; waited {timeout} s"
                        ) from None
                    time.sleep(poll)
        yield lock_path
    finally:
        os.close(fd)  # releases the lock


class AppendTarget:
    """The open end of a file being appended to; yielded by :func:`append_open`.

    Attributes:
        path: The file.
        start: Its size when the append began (after taking the lock, if any).
        written: Bytes written by this append so far.
    """

    def __init__(self, fd: int, path: pathlib.Path, start: int) -> None:
        self._fd = fd
        self.path = path
        self.start = start
        self.written = 0

    def write(self, data: bytes) -> int:
        """Write all of *data* at the end of the file; returns ``len(data)``."""
        view = memoryview(data)
        while view:
            n = os.write(self._fd, view)
            self.written += n
            view = view[n:]
        return len(data)


@contextlib.contextmanager
def append_open(
    path: PathLike, *, mkdir: bool = False, durable: bool = False, lock: bool = False
) -> Generator[AppendTarget, None, None]:
    """Append to *path* so that a failed append leaves the file as it was.

    Bytes go straight to the end of the file (``O_APPEND``), each
    :meth:`AppendTarget.write` as a single write loop, with no Python buffer in
    between. If the block raises, the file is truncated back to
    :attr:`AppendTarget.start`. That is skipped when the file grew past this
    append's own bytes, because another writer appended after it: truncating
    would destroy that writer's data, so the exception gets a note saying where
    the torn bytes are instead. Writers that may run concurrently should pass
    *lock*.

    A crash or kill during the block cannot run the rollback; readers of an
    appended format should tolerate a torn tail (see
    :func:`suthing.iter_jsonl` with ``strict=False``).

    Args:
        path: File to append to; created if missing; ``~`` is expanded.
        mkdir: Create missing parent directories first.
        durable: ``fsync`` before returning (and the directory, when this
            append created the file), so the appended bytes survive a crash.
        lock: Hold an exclusive ``flock`` on the file for the whole block, so
            concurrent appenders that also lock never interleave. POSIX only.

    Yields:
        An :class:`AppendTarget` to write bytes to.

    Raises:
        NotImplementedError: *lock* on a platform without ``fcntl``.
    """
    if lock and fcntl is None:  # pragma: no cover - not POSIX
        raise NotImplementedError("lock=True needs fcntl.flock (POSIX)")
    dest = pathlib.Path(path).expanduser()
    if mkdir:
        dest.parent.mkdir(parents=True, exist_ok=True)
    created = not dest.exists()
    fd = os.open(dest, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o666)
    try:
        if lock and fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)  # released when fd is closed
        target = AppendTarget(fd, dest, os.fstat(fd).st_size)
        try:
            yield target
            if durable:
                os.fsync(fd)
                if created:
                    _fsync_dir(dest.parent)
        except BaseException as exc:
            _roll_back(fd, target, exc)
            raise
    finally:
        os.close(fd)


def _roll_back(fd: int, target: AppendTarget, exc: BaseException) -> None:
    if target.written == 0:
        return
    end = target.start + target.written
    if os.fstat(fd).st_size == end:
        os.ftruncate(fd, target.start)
        return
    exc.add_note(
        f"{target.path}: this append wrote {target.written} bytes after offset"
        f" {target.start} and failed; another writer appended meanwhile, so"
        " nothing was removed and the file may hold a torn record"
        " (pass lock=True to rule this out)"
    )
