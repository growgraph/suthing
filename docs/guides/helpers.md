# Small helpers

Short answers to small, frequent questions.

## Batches

How do I process an iterable in groups of `n`?

```python
from suthing import batched

for batch in batched(rows, 500):
    db.insert_many(batch)  # each batch is a list; the last may be shorter
```

## Values deep inside a document

How do I read `a.b.0.c` from JSON-like data without a chain of `.get()`?

```python
from suthing import get_path

doc = {"order": {"lines": [{"sku": "A1"}]}}
get_path(doc, "order.lines.0.sku")  # "A1"
get_path(doc, "order.lines.5.sku")  # None
get_path(doc, "order.total", default=0)  # 0
get_path({"a.b": 1}, ["a.b"])  # 1: a key with a dot
```

A missing key, an index out of range or a scalar along the way gives the
default.

## Slugs

How do I turn a label into a safe file name or URL segment?

```python
from suthing import slugify

slugify("  Person / Company ")  # "Person-Company"
slugify("Café Menü", sep="_", lower=True, ascii_fold=True)  # "cafe_menu"
slugify("???", fallback="untitled")  # "untitled"
```

Every run of characters outside `A-Za-z0-9._-` becomes one separator, and
separators are stripped from both ends. `max_length` cuts the result.

## Plain JSON from anything

How do I make a value `json.dumps` accepts?

```python
from suthing import to_jsonable

to_jsonable({"when": datetime.now(), "score": numpy.float32(0.5), "tags": {"b", "a"}})
# {'when': '2026-01-02T10:15:00.123456', 'score': 0.5, 'tags': ['a', 'b']}
to_jsonable(float("nan"), nan=None)  # None
```

Enums, dates and times, `timedelta`, `Decimal`, UUIDs, paths, dataclasses,
sets and numpy values are converted; anything else raises `TypeError`. It also
works as `json.dumps(..., default=to_jsonable)`.

## Environment flags

How do I read a yes/no environment variable without a typo silently reading
as "no"?

```python
from suthing import env_flag

env_flag("MYAPP_DEBUG")  # 1/true/yes/on → True, 0/false/no/off → False
```

Unset or empty gives the default; any other value raises `ValueError`.

`load_env("settings.env")` loads a dotenv file into `os.environ` (existing
variables win unless `override=True`). To read one without touching the
environment, use `FileHandle.load("settings.env")`, which returns a dict.

## Logging

```python
from suthing import setup_logging

setup_logging("INFO")
setup_logging(config="logging.yaml")  # or .conf / .ini / .json
```

With a config file, the file decides everything and loggers that already exist
stay enabled.
