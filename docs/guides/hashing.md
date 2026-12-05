# Stable hashes and cache keys

How do I turn a value into a key that stays the same across runs, machines and
Python versions? Hash a canonical rendering of it: keys sorted, no whitespace.
`stable_hash` does exactly that.

```python
from suthing import stable_hash

stable_hash({"model": "m", "params": {"k": 3}})
stable_hash({"params": {"k": 3}, "model": "m"})  # the same: key order is ignored
stable_hash(request, length=16)  # the first 16 hex characters
```

`stable_hash(obj)` equals
`sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()`,
so it can replace that expression without changing hashes already stored.
`canonical_json` returns the text that is hashed, for use as a cache key in
its own right.

## Matching hashes taken with `ensure_ascii=False`

`stable_hash` escapes non-ASCII text, as `json.dumps` does by default. Keys
taken over `json.dumps(..., ensure_ascii=False)` hash the raw UTF-8 instead,
which gives a different digest for any non-ASCII input. Match them with
`ensure_ascii=False`:

```python
stable_hash(request, ensure_ascii=False)
# == sha256(json.dumps(request, sort_keys=True, separators=(",", ":"),
#                      ensure_ascii=False).encode()).hexdigest()
```

Keep whichever the stored keys were made with; switching changes every key
that holds non-ASCII text.

## Values JSON cannot hold

A value json cannot serialise raises `TypeError`, which keeps an accidental
`repr` out of a hash. Pass a converter to accept them on purpose:

```python
from suthing import to_jsonable

stable_hash({"when": date(2026, 1, 2)}, default=to_jsonable)
```

## Text, bytes, files and directories

```python
from suthing import bytes_hash, file_hash, text_hash, tree_hash

text_hash(prompt, length=12)
bytes_hash(payload)
file_hash("data/corpus.tar")  # read in chunks
tree_hash("data/corpus", pattern="*.json")
```

`tree_hash` covers every matching file under a directory, with its path
relative to the root, visited in sorted order: renaming a file changes the
hash, and so does changing its contents, but the order the file system lists
them in does not.

Every function takes `algorithm=` (any name `hashlib` knows, `"sha256"` by
default) and returns a hex digest.
