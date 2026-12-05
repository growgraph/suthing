# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.7.0] - 2026-12-05

### Added

- `FileHandle.append` for JSON Lines, CSV/TSV and text, compressed files included: an append adds a compressed member and never decompresses the file. A CSV/TSV header is written once and must match on later appends. A failed append leaves the file as it was; `lock=True` serialises concurrent appenders, and `durable=True` fsyncs.
- `append_jsonl`, and `append_open`, the primitive under both (rollback on failure, optional `flock` and `fsync`). `write_jsonl(append=True)` now goes through it.
- `FileHandle.loads` and `FileHandle.dumps` for in-memory bytes or text.
- `yaml_loader` and `yaml_dumper`: the safe PyYAML classes, libyaml-backed when available.
- `FileHandle.dump(..., durable=True)` fsyncs the file and its directory.
- `sort_keys` and `ensure_ascii` options on `json_text`, `encode_jsonl_row`, `write_jsonl`, `append_jsonl` and JSON / JSON Lines writes through `FileHandle` (JSON also takes `indent`); `ensure_ascii=False` on `canonical_json` and `stable_hash` matches hashes taken with it.
- `retry` and `backoff`: retry a synchronous call on the failures a predicate accepts, with exponential backoff and jitter or a delay of your own.
- `atomic_write` / `atomic_open` take `exclusive=True` (create only if absent, `FileExistsError` otherwise) and `permissions=`.
- `file_lock`: an exclusive `flock` held for a block, across processes and threads, with an optional timeout.
- `get_path`: a value deep inside JSON-like data by dotted path or segments.
- `JsonDiskCache`: JSON values on disk under caller-computed keys, one atomically written file per key.
- The documentation site is built with ProperDocs: guides per task, a guarantees page, and an API reference generated per module.
- Contributions are accepted under the Growgraph Contributor License Agreement (`CLA.md`); a `cla` check runs on every pull request.
- Tests run on Python 3.11 to 3.14, with the `zstd` extra, and CI imports every module of the releases in the `compat` dependency group against each change.

### Changed

- The PyPI homepage, the README and the docs footer link to growgraph.dev.
- YAML is read and written through libyaml when PyYAML provides it, with the same output as before.
- JSON Lines readers treat a compressed file that ends inside a member (an append cut short) as a bad last line: `strict=False` keeps the rows before it, `strict=True` raises `ValueError` where it raised `EOFError` before. `FileHandle.load` and `FileHandle.iter` pass `strict` and `require_object` through for JSON Lines.
- `.zst` files are read across all their frames explicitly.
- YAML loading refuses a mapping that states the same key twice (`ConstructorError` with the line), instead of keeping the last value. Overriding a key brought in by `<<:` stays allowed.
- JSON and JSON Lines writing refuses `nan` and `inf` with `ValueError` instead of writing the non-standard `NaN` / `Infinity`; convert first, e.g. `to_jsonable(value, nan=None)`. `stable_hash` and `canonical_json` are unchanged.

### Deprecated

- The 0.5 compatibility shims stay, still deprecated: `FileHandle.load(fpath=...)`, `Timer.mins` / `Timer.secs` and the `strenum` dependency. Their removal will be announced a release ahead.

### Fixed

- `durable=True` also fsyncs the directory: after the rename in `atomic_open` / `atomic_write`, and when an append creates the file, so the new entry survives a crash.

## [0.6.1]

Compatibility release for code written against 0.5.x. Packages that pinned `suthing>=0.5` without an upper bound broke on a fresh install of 0.6.0; with 0.6.1 they work unchanged. The shims below stay until a later minor release announces their removal; move off them, and cap your pin below the next minor (`suthing>=0.6.1,<0.7`).

### Changed

- `strenum` is a dependency again. suthing does not use it, but code that imported `strenum` while only receiving it through suthing 0.5 failed with `ModuleNotFoundError` on 0.6.0.

### Deprecated

- `FileHandle.load(fpath=...)` is accepted again and emits `DeprecationWarning`; pass the path positionally.
- `Timer.mins` and `Timer.secs` are back and emit `DeprecationWarning`; use `Timer.elapsed` or `Timer.format()`.

## [0.6.0] - 2026-09-22

### Added

- `suthing.jsonl`: `iter_jsonl` (streaming, strict or skip-and-warn), `read_jsonl` returning `(rows, errors)` with line numbers, and `write_jsonl` (append and atomic modes). All accept compressed files.
- `suthing.hashing`: `canonical_json`, `stable_hash`, `text_hash`, `bytes_hash`, `file_hash`, `tree_hash`. `stable_hash(obj)` is byte-identical to `sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")))`, so existing stored hashes stay valid.
- `suthing.fs`: `atomic_write` / `atomic_open` (same-directory temp file + `os.replace`; keeps permissions; optional `fsync`), `open_compressed`, `expand_path`.
- `.bz2` and `.xz` compression, plus `.zst` via the new `zstd` extra.
- `FileHandle.load_resource(package, name)` for data shipped inside a package, and `FileHandle.iter` for streaming JSONL, text lines and CSV chunks.
- TSV support, `.jsonl` / `.ndjson` extensions, and a `.env` writer.
- `Timer`: live `elapsed` inside the block, `elapsed_ms`, `format(digits)`, an optional `label` and `log` callback, and decorator use.
- `diff()` returning a `Difference` (path, expected, actual, reason) for every mismatch, with `rel_tol` / `abs_tol`, `ignore_order` and `max_diffs`.
- `Profiler` / `profiled`: opt-in profiling through a context variable, so decorated functions no longer need a `_profiler` argument; `Profiler.summary()` gives count, total, mean, median and max per key.
- `to_jsonable`, `batched`, `slugify`, `env_flag`, `load_env`, `setup_logging`, `utc_now_iso`, `format_duration`.
- `py.typed` marker, Python 3.13 classifier, and a pytest step in CI.

### Changed

- **Breaking:** `FileHandle.load(path, *, how=None, **kwargs)` takes one path. Package data moves to `load_resource(package, name)`, and the `fpath=` keyword is gone. Unexpected keyword arguments raise `TypeError` (only CSV/TSV forward them to pandas).
- **Breaking:** an unknown extension raises `ValueError` instead of falling back to text. `how=` now overrides the extension; before, it was ignored whenever the extension was recognised.
- **Breaking:** `.jsonld` is read and written as JSON (JSON-LD). JSON Lines use `.jsonl` / `.ndjson`, and `FileType.JSONLD` is renamed `FileType.JSONL`.
- **Breaking:** `equals` compares lengths. It used `zip` and reported `[1, 2]` and `[1]` as equal. It now also compares sets as sets, treats `nan` as equal to `nan`, and no longer logs at ERROR level.
- **Breaking:** loading a dotenv file returns a `dict` and leaves `os.environ` alone; use `load_env` to export it.
- **Breaking:** YAML loads with `safe_load`. Dumps keep key order and write non-ASCII text as-is. Enums, tuples, paths, `Decimal` and similar values are written as plain YAML instead of `!!python/...` tags.
- JSON dumps write non-ASCII text as-is and convert enums, dates, UUIDs, paths and numpy values through `to_jsonable`.
- `FileHandle.dump` writes atomically by default, returns the written path, and takes `mkdir=`. It raises `TypeError` on a value the format cannot hold instead of writing an empty or `repr`'d file. Text into a `.gz` file works; it used to raise `TypeError`.
- pandas is imported only when a CSV/TSV file is read or written.

### Removed

- **Breaking:** `Timer.mins` and `Timer.secs` (restored as deprecated in 0.6.1).
- **Breaking:** `secureit`, `timeit`, `Report`, `Return`, `SProfiler`, `profile` and the `suthing.decorate` module. Use `Profiler` / `profiled` for profiling and `Timer` for timing.
- Unused runtime dependencies `dataclass-wizard` and `strenum` (`strenum` restored in 0.6.1). `mkdocs-gen-files` moves to the `docs` dependency group.

## [0.5.1] - 2026-02-01

### Changed

- Require Python ≥3.11 (drop 3.10).
- Drop the upper pin on `dataclass-wizard`.
- Add `ty` to the `dev` dependency group for type checking.

## [0.5.0] - 2025-11-09

### Removed

- **Breaking:** remove the `suthing.connection` package (`ConnectionConfig`, `ConfigFactory`, and DB/WSGI connection configs). Connection configuration no longer ships with this library.
- Dedicated pytest GitHub Actions workflow; checks run through pre-commit.

## [0.4.0] - 2025-05-01

Historical release that reshaped the connection-configuration API (URL/`username`/`password` parameters, factory changes). That API was removed entirely in [0.5.0](#050---2025-11-09).

## [0.3.0] - 2025-01-15

- published on pypi

## [0.2.4] - 2023-09-01

- FileHandle
  - added support for reading .env files and pushing them to environment

## [0.2.3] - 2023-08-30

- switched to python 3.10
- FileHandle
  - added support for reading txt files by default
  - if a single argument to FileHandle.load() is not named it is interpreted as filepath
