# Quick start

A tour of the calls most projects use, one short block each. Every name is
importable from `suthing` directly.

## Read and write a file

The format comes from the extension, and a compression suffix is handled on
the way:

```python
from suthing import FileHandle

config = FileHandle.load("config.yaml")
FileHandle.dump(config, "out/config.json.gz", mkdir=True)  # atomic
```

An extension suthing does not know is an error; name the format instead:

```python
from suthing import FileType

notes = FileHandle.load("notes.secret", how=FileType.TXT)
```

## Append to a log

```python
FileHandle.append([{"step": "load", "ok": True}], "out/run.jsonl.gz")
```

The existing file is never decompressed, and an append that fails leaves it as
it was. [Appending to a file](../guides/appending.md) covers CSV, locking and
reading back after a crash.

## Make a cache key

```python
from suthing import stable_hash

key = stable_hash({"model": "m", "params": {"k": 3}}, length=16)
```

Key order does not matter: equal values give equal keys.

## Time a block

```python
from suthing import Timer

with Timer() as t:
    rows = FileHandle.load("events.jsonl")
print(t.elapsed_str)  # "0.42 sec"
```

## Compare two structures in a test

```python
from suthing import diff

problems = diff(expected, actual, rel_tol=1e-9)
assert not problems, "\n".join(map(str, problems))
```

Each problem names its path, such as `$.a.c[2]: missing item`.

## Next

- [Guarantees](../guarantees.md): what each write promises, and what is refused.
- [Guides](../guides/index.md): one page per task.
- [Python API](../reference/python/file_handle.md): every function and its arguments.
