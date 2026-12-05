# Appending to a file

How do I add records to a log, even a gzipped one, without rewriting it?
`FileHandle.append` writes the new records at the end. A compressed file gains
a new compressed member, which every reader of that format reads as part of the
same stream, so nothing already in the file is decompressed.

```python
from suthing import FileHandle

FileHandle.append([{"step": "load", "ok": True}], "out/run.jsonl.gz")
FileHandle.append([{"step": "write", "ok": False}], "out/run.jsonl.gz")

FileHandle.load("out/run.jsonl.gz")
# [{'step': 'load', 'ok': True}, {'step': 'write', 'ok': False}]
```

JSON Lines, CSV/TSV and text can be appended to. YAML, JSON, pickle and dotenv
are whole documents and are refused; use `dump` for them.

## When an append fails

If an append raises (a value JSON cannot encode, a full disk), the file is
truncated back to its size before the call, so it reads as it did. Each call is
all or nothing.

## Several writers

Processes that append to the same file should pass `lock=True`. Each append
then holds an exclusive lock, so the records of one call stay together and a
failed append can always roll back:

```python
FileHandle.append(batch, "shared/results.jsonl", lock=True)
```

Pass `durable=True` when the records must survive a crash, not just a
concurrent reader: the file (and its directory, when the append creates it) is
synced to disk before the call returns.

## CSV and TSV

The header is written only into an empty or missing file. Later appends must
produce the same header with the same arguments, or they are refused:

```python
import pandas as pd

day1 = pd.DataFrame({"sensor": ["a"], "value": [0.5]})
day2 = pd.DataFrame({"sensor": ["b"], "value": [0.7]})
FileHandle.append(day1, "readings.csv.gz", index=False)
FileHandle.append(day2, "readings.csv.gz", index=False)
```

Only the first line of the existing file is read, to check the header.

## Reading back after a crash

A process killed mid-append can leave an incomplete record at the end of the
file. Read such a file with `strict=False` to keep everything before it:

```python
from suthing import iter_jsonl, read_jsonl

rows = FileHandle.load("out/run.jsonl.gz", strict=False)

for row in iter_jsonl("out/run.jsonl.gz", strict=False):
    handle(row)

rows, errors = read_jsonl("out/run.jsonl.gz")  # errors lists the torn tail
```

## Batching

Every call writes at least one compressed member, and a small member compresses
less well than a large one. Collect records and append them in batches rather
than one per call; [`batched`](helpers.md#batches) helps.

## Without `FileHandle`

`append_jsonl(rows, path)` is the same JSON Lines append. `append_open(path)`
is the primitive under both: a context manager that yields a target for raw
bytes and rolls back when the block raises.

```python
from suthing import append_open

with append_open("out/raw.bin", lock=True) as out:
    out.write(b"header")
    out.write(payload)
```
