# Comparing nested structures

Where exactly do these two structures differ? `diff` walks both and lists
every difference with its path; `equals` is its yes-or-no form and stops at
the first one.

```python
from suthing import diff, equals

expected = {"a": {"b": 1, "c": [1, 2, 3]}}
actual = {"a": {"b": 1, "c": [1, 2]}}

equals(expected, actual)  # False
for d in diff(expected, actual):
    print(d)
# $.a.c[2]: missing item (expected=3, actual=<missing>)
```

In a test, the paths make a failing assertion readable:

```python
problems = diff(expected, actual)
assert not problems, "\n".join(map(str, problems))
```

## How values are compared

- Mappings key by key, sets as sets, other iterables (lists, tuples,
  generators, arrays) item by item, so a length mismatch shows as missing or
  unexpected items.
- Numbers of different types compare by value; `nan` equals `nan`; `bool` is
  not a number.
- Everything else with `==`.

## Options

| Option | Effect |
|---|---|
| `rel_tol`, `abs_tol` | Numbers within tolerance match (`math.isclose`). |
| `ignore_order=True` | Sequences match as multisets. Quadratic in their length. |
| `max_diffs=n` | Stop after `n` differences (`diff` only). |

```python
diff(expected, actual, rel_tol=1e-9, ignore_order=True)
```

Each `Difference` carries `path`, `expected`, `actual` and `reason` for code
that wants more than the printed line.
