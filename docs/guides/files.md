# Reading and writing files

How do I read and write a file without caring about its format or
compression? Give `FileHandle` the path: the extension picks the format and a
compression suffix is handled on the way.

```python
from suthing import FileHandle

config = FileHandle.load("config.yaml")
FileHandle.dump(config, "out/config.json.gz", mkdir=True)
```

## Formats

| Extension | Reads as | Writes from |
|---|---|---|
| `.yaml`, `.yml` | any YAML value | any value YAML can hold |
| `.json`, `.jsonld` | any JSON value | any JSON value |
| `.jsonl`, `.ndjson` | a list, one value per line | an iterable of values |
| `.csv`, `.tsv` | a pandas `DataFrame` | a `DataFrame` or `Series` |
| `.txt`, `.md` | `str` | `str` |
| `.env` | `dict[str, str]` (the environment is untouched) | a mapping |
| `.pkl`, `.pickle` | any object | any picklable object |

Any of them may end in `.gz`, `.bz2`, `.xz` or `.zst` (the last needs
`pip install "suthing[zstd]"`). An unknown extension is an error; name the
format with `how=`:

```python
from suthing import FileType

notes = FileHandle.load("notes.secret", how=FileType.TXT)
```

Values JSON and YAML cannot hold themselves (dates, enums, `Decimal`, UUIDs,
paths, dataclasses, numpy scalars and arrays) are converted with
[`to_jsonable`](helpers.md#plain-json-from-anything) on the way out.

## Options per format

CSV and TSV pass keyword arguments to pandas:

```python
df = FileHandle.load("table.tsv.gz", dtype={"id": str})
FileHandle.dump(df, "out/table.csv", index=False)
```

JSON Lines takes `strict` and `require_object` when reading (see
[reading a file that was cut short](../guarantees.md#reading-a-file-that-was-cut-short)):

```python
rows = FileHandle.load("events.jsonl", strict=False)
```

JSON writing takes `indent` (2 by default), `sort_keys` and `ensure_ascii`;
JSON Lines writing takes the last two. Sorted keys make files that people diff
stable:

```python
FileHandle.dump(manifest, "out/manifest.json", sort_keys=True)
FileHandle.dump(rows, "out/rows.jsonl", sort_keys=True, ensure_ascii=True)
```

Every other format refuses extra arguments, so a misspelt option is caught.

## Large files

`FileHandle.iter` streams JSON Lines, text lines and CSV chunks instead of
loading the whole file:

```python
for record in FileHandle.iter("events.jsonl.gz"):
    handle(record)

for chunk in FileHandle.iter("big.csv.gz", chunksize=50_000):
    process(chunk)
```

## Data in memory

`loads` and `dumps` work on bytes or text already in memory, for example a
request body. The format must be named, since there is no file name:

```python
manifest = FileHandle.loads(request_body, how="yaml")
payload = FileHandle.dumps(manifest, how="json")  # bytes, as dump writes them
```

## Data shipped in a package

```python
defaults = FileHandle.load_resource("mypkg.data", "defaults.yaml")
```

## YAML with other libraries

The YAML classes `FileHandle` uses are exported for direct use, for example to
keep another library's dump options:

```python
import yaml
from suthing import yaml_dumper, yaml_loader

data = yaml.load(text, Loader=yaml_loader)
text = yaml.dump(data, Dumper=yaml_dumper, sort_keys=False, width=100)
```

Both are safe classes, built on libyaml when PyYAML has it. The loader refuses
a mapping that states a key twice.
