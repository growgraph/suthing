# Contributing

## Licensing your contribution

suthing is released under the MIT License. Before we can merge your first pull
request, you need to accept the
[Growgraph Contributor License Agreement](https://github.com/growgraph/suthing/blob/main/CLA.md)
(CLA). You do it once, and it covers all your future contributions to
Growgraph projects. You keep the copyright in your work, and everything you
contribute stays available under an open source license.

When you open a pull request, a bot checks whether you have accepted the CLA.
If you have not, it comments with a link. Read the agreement and reply on the
pull request with:

```
I have read the Growgraph CLA and I accept it.
```

The `cla` check then turns green. You can also sign the agreement on paper:
see its section 11.

**Contributing as part of your job?** Contributions written at work are
welcome. Many employers own what their employees write, though, so before you
contribute, either get your employer's permission or ask them to sign our
Corporate CLA (write to team@growgraph.dev). If you are not sure whether your
employer has a claim, ask them first.

Do not submit code you did not write without telling us its source and
license.

Every commit must be authored with an e-mail address linked to your GitHub
account; otherwise the check cannot match the commit to your acceptance.

## Setup

```bash
git clone https://github.com/growgraph/suthing.git
cd suthing
uv sync --group dev --extra zstd
uv run pre-commit install
```

## Before a pull request

```bash
uv run pytest test
uv run ty check suthing test
uv run pre-commit run --all-files
```

Every contributor to the pull request must have accepted the CLA: the `cla`
check is green.

## Code

- Type hints on every function; Google-style docstrings on public names. The
  [Python API](reference/python/file_handle.md) is generated from them, so a
  new module is documented by its docstrings alone.
- suthing stays small: synchronous code, no pydantic, no HTTP. A helper
  belongs here when several projects need it and it does not depend on their
  domain.
- A change to anything persisted (a hash, the bytes of a written file) must
  keep existing output identical, or say so in `CHANGELOG.md`.
- Add tests with every change and a line to `CHANGELOG.md` under
  `[Unreleased]`.

## Docs

The site is built with [ProperDocs](https://pypi.org/project/properdocs/):

```bash
uv sync --group docs
uv run properdocs serve
uv run properdocs build --strict
```

Guides live in `docs/guides/`; the API reference is generated at build time
and is never committed.

## Reporting a problem

Open an issue with the Python and suthing versions, the smallest code that
shows the problem, and what you expected instead.
