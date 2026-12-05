# Installation

suthing needs Python 3.11 or later.

```bash
pip install suthing
```

It installs PyYAML, python-dotenv and pandas; pandas is imported only when a
CSV or TSV file is read or written.

Zstandard (`.zst`) files need one optional package:

```bash
pip install "suthing[zstd]"
```

Check the installation:

```python
import suthing

print(suthing.__version__)
```

## Development

The repository uses [uv](https://docs.astral.sh/uv/) and dependency groups
(not extras):

```bash
git clone https://github.com/growgraph/suthing.git
cd suthing
uv sync --group dev --extra zstd
uv run pre-commit install
uv run pytest test
uv run ty check suthing test
```

[Contributing](../contributing.md) covers the rest of the workflow.
