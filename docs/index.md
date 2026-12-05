---
hide:
- navigation
- toc
---

<div class="su-hero" markdown>
<div markdown>

# suthing

Small, dependable Python utilities for the chores every project repeats:
reading and writing files, appending to logs, hashing, timing and comparing.
{ .su-lead }

One call reads or writes a file in the format its name says, compressed or
not. Writes are atomic, appends roll back when they fail, and YAML and JSON are
held to their standards, so a bad file is refused instead of read wrong.

```bash
pip install suthing
```

[Quick start](getting_started/quickstart.md){ .md-button .md-button--primary }
[Guides](guides/index.md){ .md-button }

</div>
<div markdown>

```python
from suthing import FileHandle, Timer, stable_hash

config = FileHandle.load("config.yaml")
rows = FileHandle.load("events.jsonl.gz")

with Timer("export") as t:
    FileHandle.dump(rows, "out/events.json", mkdir=True)

FileHandle.append([{"event": "exported"}], "out/log.jsonl.gz")

key = stable_hash(config, length=16)
```

</div>
</div>

<div class="su-columns" markdown>
<div markdown>

### Files

YAML, JSON, JSON Lines, CSV/TSV, text, dotenv and pickle, chosen by
extension, with `.gz`, `.bz2`, `.xz` and `.zst` handled on the way.
[Reading and writing files](guides/files.md)

</div>
<div markdown>

### Safe writes

Atomic replacement, appends that leave the file as it was on failure,
optional `fsync` and locking for concurrent writers.
[What each call guarantees](guarantees.md)

</div>
<div markdown>

### Small tools

Stable hashes and a disk cache, retries with backoff, a timer and an opt-in
profiler, deep `diff` for tests, and helpers such as `get_path` and `batched`.
[All guides](guides/index.md)

</div>
</div>
