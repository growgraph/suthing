# Guarantees

What each call promises, so code built on suthing can rely on it rather than
re-check it.

## Writes

| Call | On success | When it fails |
|---|---|---|
| `FileHandle.dump`, `atomic_write`, `atomic_open` | The file is replaced in one step (`os.replace` of a temporary file in the same directory). A reader sees the old contents or the new, never a mix. The file keeps its permissions, or gets `0o666 & ~umask` when new. | The temporary file is removed and the target is untouched. A value the format cannot hold is refused before anything is written. |
| `FileHandle.append`, `append_jsonl`, `write_jsonl(append=True)`, `append_open` | The new bytes go to the end of the file with `O_APPEND`, each piece in a single write loop. Compressed files gain whole members; nothing already in the file is read back or rewritten. | The file is truncated back to its size before the append, so it reads as it did. The one exception: if another writer appended in the meantime, nothing is removed and the exception carries a note saying where the partial bytes are. |
| `dump(..., atomic=False)` | Written in place. | A partial file may remain. |

Two options strengthen these:

- **`durable=True`** calls `fsync` on the file and on its directory (after the
  rename, or when an append creates the file), so the result survives a crash
  or power loss, not only a concurrent reader.
- **`lock=True`** (appends, POSIX) holds an exclusive `flock` for the whole
  append, so concurrent appenders that also lock never interleave and a failed
  append can always roll back.

A crash or `kill -9` during an append cannot run the rollback. Readers of an
appended file should tolerate a torn tail; see [below](#reading-a-file-that-was-cut-short).

## What is refused

suthing refuses input that other tools would misread, rather than guessing:

| Situation | Result |
|---|---|
| An extension suthing does not know | `ValueError`; pass `how=FileType.<X>` |
| A keyword argument the format does not take | `TypeError` |
| A YAML mapping that states the same key twice | `yaml.constructor.ConstructorError` with the file and line. Overriding a key brought in by `<<:` stays allowed. |
| `nan` or `inf` in JSON or JSON Lines output | `ValueError`: standard JSON has no such values. Convert first, e.g. `to_jsonable(value, nan=None)`. YAML writes them as `.nan` / `.inf`. |
| Appending to YAML, JSON, pickle or dotenv | `ValueError`: these are whole documents; use `dump` |
| A CSV/TSV append whose header differs from the file's | `ValueError`, file untouched |

## Reading a file that was cut short

A compressed file whose last member is incomplete, or a plain file whose last
line is, counts as one bad line at its end:

- `strict=True` (the default) raises `ValueError` naming the line.
- `strict=False` logs a warning and keeps every row before it.
- `read_jsonl` returns the rows it could read and lists the problem among its
  errors.

## Formats

- YAML is loaded with a safe loader (no arbitrary objects) and written in
  insertion order. libyaml is used when PyYAML has it, with the same results.
- A compressed file may hold several members (frames, for zstd) one after
  another; every reader treats them as one stream.
- Pickle loads arbitrary objects: only unpickle files you trust.
