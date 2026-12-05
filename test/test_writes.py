import math
import os
import stat

import pytest

import suthing.fs
from suthing import FileHandle, append_jsonl, atomic_write, file_hash
from suthing.jsonl import json_text


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_json_dump_refuses_non_finite_floats(tmp_path, bad):
    path = tmp_path / "f.json"
    with pytest.raises(ValueError, match="to_jsonable"):
        FileHandle.dump({"x": [1.0, bad]}, path)
    assert not path.exists()
    with pytest.raises(ValueError, match="JSON has no NaN"):
        FileHandle.dumps({"x": bad}, how="json")


def test_jsonl_append_refuses_nan_and_leaves_file(tmp_path):
    path = tmp_path / "rows.jsonl.gz"
    FileHandle.dump([{"i": 0}], path)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="JSON has no NaN"):
        append_jsonl([{"i": 1}, {"i": math.nan}], path)
    assert path.read_bytes() == before


def test_nan_survives_to_jsonable_route(tmp_path):
    from suthing import to_jsonable

    path = FileHandle.dump(to_jsonable({"x": math.nan}, nan=None), tmp_path / "f.json")
    assert FileHandle.load(path) == {"x": None}


def test_yaml_keeps_nan():
    assert math.isnan(
        FileHandle.loads(FileHandle.dumps(math.nan, how="yaml"), how="yaml")
    )


def test_json_text_is_standard_and_readable():
    assert json_text({"é": [1, 2.5, None]}) == '{"é": [1, 2.5, null]}'


def _record_fsyncs(monkeypatch):
    kinds: list[str] = []
    real = os.fsync

    def fsync(fd):
        kinds.append("dir" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
        return real(fd)

    monkeypatch.setattr(suthing.fs.os, "fsync", fsync)
    return kinds


def test_durable_atomic_write_syncs_the_directory(tmp_path, monkeypatch):
    kinds = _record_fsyncs(monkeypatch)
    atomic_write(tmp_path / "f.txt", "x", durable=True)
    assert kinds == ["file", "dir"]
    kinds.clear()
    atomic_write(tmp_path / "g.txt", "x")
    assert kinds == []


def test_durable_append_syncs_the_directory_only_on_creation(tmp_path, monkeypatch):
    kinds = _record_fsyncs(monkeypatch)
    path = tmp_path / "rows.jsonl"
    FileHandle.append([{"i": 0}], path, durable=True)
    assert kinds == ["file", "dir"]
    kinds.clear()
    FileHandle.append([{"i": 1}], path, durable=True)
    assert kinds == ["file"]


def test_file_hash_matches_hashlib(tmp_path):
    import hashlib

    data = os.urandom(3 * (1 << 20) + 7)
    path = tmp_path / "blob.bin"
    path.write_bytes(data)
    assert file_hash(path) == hashlib.sha256(data).hexdigest()
    assert (
        file_hash(path, algorithm="md5", length=8) == hashlib.md5(data).hexdigest()[:8]
    )


def test_durable_dump_syncs_file_and_directory(tmp_path, monkeypatch):
    kinds = _record_fsyncs(monkeypatch)
    FileHandle.dump({"a": 1}, tmp_path / "f.json.gz", durable=True)
    assert kinds == ["file", "dir"]
    with pytest.raises(ValueError, match="atomic"):
        FileHandle.dump({"a": 1}, tmp_path / "g.json", atomic=False, durable=True)
