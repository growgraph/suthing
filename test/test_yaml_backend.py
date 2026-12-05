import importlib
import io
from datetime import date

import pandas as pd
import pytest
import yaml
from yaml.constructor import ConstructorError

import suthing.file_handle as fh
from suthing import FileHandle, FileType

DOCS = [
    {"name": "é ü 中文", "items": [1, 2.5, None, True], "nested": {"a": {"b": [{}]}}},
    {"text": "line one\nline two\n", "folded": "x " * 60, "empty": ""},
    {"when": date(2026, 1, 2), "pair": (1, 2), "keys": ["yes", "no", "on", "~"]},
    [{"anchor": [1, 2]}, {"anchor": [1, 2]}],
]


class _PureDumper(yaml.SafeDumper):
    pass


_PureDumper.add_representer(tuple, _PureDumper.represent_list)
_PureDumper.add_multi_representer(object, fh._represent_other)


@pytest.mark.parametrize("doc", DOCS)
def test_fast_backend_matches_pure_python(doc):
    fast = FileHandle.dumps(doc, how="yaml")
    pure = yaml.dump(
        doc, Dumper=_PureDumper, sort_keys=False, allow_unicode=True
    ).encode()
    assert fast == pure
    assert yaml.load(fast, Loader=fh.yaml_loader) == yaml.safe_load(fast)


def test_shared_anchors_load_alike():
    text = "base: &b {x: 1}\nderived: *b\n"
    assert yaml.load(text, Loader=fh.yaml_loader) == yaml.safe_load(text)


def test_pure_python_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(yaml, "__with_libyaml__", False)
    try:
        module = importlib.reload(fh)
        assert issubclass(module.yaml_loader, yaml.SafeLoader)
        assert not issubclass(module.yaml_loader, yaml.CSafeLoader)
        assert module.yaml_dumper is yaml.SafeDumper
        with pytest.raises(ConstructorError, match="duplicate key"):
            yaml.load("a: 1\na: 2\n", Loader=module.yaml_loader)
        path = tmp_path / "f.yaml"
        module.FileHandle.dump({"a": (1, 2)}, path)
        assert module.FileHandle.load(path) == {"a": [1, 2]}
    finally:
        monkeypatch.undo()
        importlib.reload(fh)


@pytest.mark.parametrize(
    "how, item",
    [
        ("yaml", {"a": [1, 2], "b": "é"}),
        ("json", {"a": [1, 2], "b": "é"}),
        ("jsonl", [{"a": 1}, {"b": "é"}]),
        ("txt", "hello\n"),
        ("pkl", {"a": {1, 2}}),
        ("env", {"KEY": "value"}),
    ],
)
def test_loads_dumps_round_trip(how, item):
    data = FileHandle.dumps(item, how=how)
    assert isinstance(data, bytes)
    assert FileHandle.loads(data, how=how) == item


def test_loads_accepts_str():
    assert FileHandle.loads("a: 1\n", how=FileType.YAML) == {"a": 1}


def test_loads_csv():
    df = pd.DataFrame([[1, 2]], columns=["a", "b"])
    data = FileHandle.dumps(df, how="csv", index=False)
    pd.testing.assert_frame_equal(FileHandle.loads(data, how="csv"), df)


def test_dumps_matches_dump(tmp_path):
    item = {"a": [1, 2], "b": "é"}
    for how in ("yaml", "json"):
        path = FileHandle.dump(item, tmp_path / f"f.{how}")
        assert FileHandle.dumps(item, how=how) == path.read_bytes()


def test_loads_rejects_unknown_kwargs():
    with pytest.raises(TypeError):
        FileHandle.loads(b"{}", how="json", strict=False)
    with pytest.raises(TypeError, match="accepted: ensure_ascii, indent, sort_keys"):
        FileHandle.dumps({}, how="json", separators=(",", ":"))
    with pytest.raises(TypeError, match="unexpected"):
        FileHandle.dumps({}, how="yaml", sort_keys=True)


def test_jsonl_load_passes_strict(tmp_path):
    path = tmp_path / "f.jsonl"
    path.write_bytes(b'{"a": 1}\nnot json\n')
    with pytest.raises(ValueError, match="line 2"):
        FileHandle.load(path)
    assert FileHandle.load(path, strict=False) == [{"a": 1}]
    assert FileHandle.loads(io.BytesIO(b"[1]\n").read(), how="jsonl") == [[1]]


@pytest.mark.parametrize(
    "text, key, line",
    [
        ("a: 1\nb: 2\na: 3\n", "'a'", 3),
        ("top:\n  x: 1\n  x: 2\n", "'x'", 3),
        ("- {k: 1, k: 2}\n", "'k'", 1),
        ("1: one\n1: uno\n", "1", 2),
    ],
)
def test_duplicate_keys_are_refused(tmp_path, text, key, line):
    path = tmp_path / "f.yaml"
    path.write_text(text)
    with pytest.raises(ConstructorError) as info:
        FileHandle.load(path)
    assert info.value.problem == f"found duplicate key {key}"
    mark = info.value.problem_mark
    assert mark is not None
    assert mark.line + 1 == line
    assert str(path) in str(info.value)


def test_overriding_a_merged_key_is_allowed():
    text = "base: &b {x: 1, y: 2}\nderived:\n  <<: *b\n  x: 10\n"
    assert FileHandle.loads(text, how="yaml")["derived"] == {"x": 10, "y": 2}


def test_equal_keys_in_different_mappings_are_fine():
    assert FileHandle.loads("a: {k: 1}\nb: {k: 2}\n", how="yaml") == {
        "a": {"k": 1},
        "b": {"k": 2},
    }
