# Caching results on disk

How do I keep the results of expensive calls, such as model answers or
embeddings, between runs? `JsonDiskCache` stores each JSON value in its own
file under a key you compute:

```python
from suthing import JsonDiskCache, stable_hash

cache = JsonDiskCache("~/.cache/myapp/answers")

key = stable_hash(request)
answer = cache.get(key)
if answer is None:
    answer = ask(request)
    cache.set(key, answer)
```

Entries are written atomically: a reader never sees a half-written entry, and
two processes filling the same key leave one complete value.

## Keys

suthing never derives a key from your data. Compute it the way the cache has
always been keyed, so entries written before stay valid. For a new cache,
`stable_hash` of the request is a good choice; pass `ensure_ascii=False` if the
key must match hashes taken over `json.dumps(..., ensure_ascii=False)`.

A key must match `[A-Za-z0-9_-]+`, so it can never name a path outside the
cache.

## Layout

An entry lives at `<root>/<key[:2]>/<key>.json`, so no directory grows too
large. `fanout=0` keeps every entry in the root; `fanout=3` uses three
characters.

```python
cache = JsonDiskCache("vectors", fanout=0, sort_keys=True, indent=2)
```

## Other operations

```python
key in cache  # an entry exists (a stored None counts)
cache.get(key, "none")  # a default other than None
cache.delete(key)
for key in cache:
    ...  # every stored key
```
