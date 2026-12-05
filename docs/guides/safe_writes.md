# Writing a file safely

How do I write a file that no reader ever sees half-written? Write it to a
temporary file beside the target and rename it over the target in one step.
`FileHandle.dump` does this by default; `atomic_write` and `atomic_open` do it
for bytes or text you produce yourself.

```python
from suthing import FileHandle, atomic_write

FileHandle.dump(state, "checkpoints/state.json")  # atomic
atomic_write("checkpoints/READY", "ok")
```

A reader opening the file sees the old contents or the new, never a mix. If
the write raises, the temporary file is removed and the old file stays as it
was. The new file keeps the old one's permissions.

## Surviving a crash

Atomic replacement protects readers; it does not by itself make the new
contents survive a power loss. Pass `durable=True` to sync the data and the
directory entry to disk before the call returns:

```python
FileHandle.dump(state, "checkpoints/state.json", durable=True)
atomic_write("checkpoints/READY", "ok", durable=True)
```

## Streaming into an atomic file

`atomic_open` yields a binary stream; the target is replaced only when the
block exits without an exception:

```python
from suthing import atomic_open

with atomic_open("out/report.csv", mkdir=True) as f:
    for line in render_lines():
        f.write(line.encode())
```

To compress what you stream, wrap the stream with
[`suthing.fs.wrap_compressed`](../reference/python/fs.md).

## Creating a file only once

`exclusive=True` creates the file only if the name is free: the finished
temporary file is hard-linked into place, which fails when the name is taken.
Of several processes racing to create the same file, exactly one succeeds; the
others get `FileExistsError` and the file is never overwritten.

```python
try:
    atomic_write(f"claims/{job_id}", worker_id, exclusive=True)
except FileExistsError:
    pass  # another worker has it
```

## Permissions

The new file keeps the old one's permissions. Pass `permissions=` to set them,
for example to keep a file private from the start:

```python
atomic_write("state/token", token, permissions=0o600)
```

## One writer at a time

When a change reads a file, decides, and writes it back, two writers can
interleave between the read and the write. `file_lock` makes such sections
take turns, across processes and threads:

```python
from suthing import file_lock

with file_lock("data/ledger.lock"):
    ledger = FileHandle.load("data/ledger.yaml")
    ledger["count"] += 1
    FileHandle.dump(ledger, "data/ledger.yaml")
```

The lock is advisory: it orders code that takes the same lock file. It is
released when the block exits, also on an exception or when the process dies.
`timeout=` raises `TimeoutError` instead of waiting indefinitely; `timeout=0`
tries once. POSIX only.

## Creating directories

`dump`, `append`, `atomic_write` and `atomic_open` take `mkdir=True` to create
missing parent directories first.
