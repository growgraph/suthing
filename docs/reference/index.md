# Reference

The [Python API](python/file_handle.md) has one page per module, generated
from the docstrings. Every public name is also importable from `suthing`
directly.

| Module | Holds |
|---|---|
| [`file_handle`](python/file_handle.md) | `FileHandle`, `FileType`, `yaml_loader`, `yaml_dumper` |
| [`jsonl`](python/jsonl.md) | `iter_jsonl`, `read_jsonl`, `write_jsonl`, `append_jsonl`, `json_text` |
| [`fs`](python/fs.md) | `atomic_write`, `atomic_open`, `append_open`, `file_lock`, `open_compressed`, `expand_path` |
| [`hashing`](python/hashing.md) | `stable_hash`, `canonical_json`, `text_hash`, `bytes_hash`, `file_hash`, `tree_hash` |
| [`timer`](python/timer.md) | `Timer`, `format_duration`, `utc_now_iso` |
| [`profiling`](python/profiling.md) | `Profiler`, `profiled`, `ProfileStats` |
| [`retry`](python/retry.md) | `retry`, `backoff` |
| [`cache`](python/cache.md) | `JsonDiskCache` |
| [`compare`](python/compare.md) | `diff`, `equals`, `Difference` |
| [`nested`](python/nested.md) | `get_path` |
| [`jsonable`](python/jsonable.md) | `to_jsonable` |
| [`iterx`](python/iterx.md) | `batched` |
| [`text`](python/text.md) | `slugify` |
| [`environ`](python/environ.md) | `env_flag`, `load_env` |
| [`log`](python/log.md) | `setup_logging` |
