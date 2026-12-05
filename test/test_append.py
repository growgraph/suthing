import multiprocessing
import os
import pathlib

import pandas as pd
import pytest

import suthing.fs
import suthing.jsonl
from suthing import FileHandle, append_jsonl, iter_jsonl, read_jsonl, write_jsonl

COMPRESSIONS = ["", ".gz", ".bz2", ".xz", ".zst"]


def _skip_without_codec(compression: str) -> None:
    if compression == ".zst":
        pytest.importorskip("zstandard")


@pytest.mark.parametrize("compression", COMPRESSIONS)
def test_jsonl_appends_read_as_one_file(tmp_path, compression):
    _skip_without_codec(compression)
    path = tmp_path / f"rows.jsonl{compression}"
    FileHandle.dump([{"i": 0}, {"i": 1}], path)
    assert FileHandle.append([{"i": 2}], path) == 1
    assert FileHandle.append(({"i": i} for i in (3, 4)), path) == 2
    assert [r["i"] for r in FileHandle.load(path)] == [0, 1, 2, 3, 4]


@pytest.mark.parametrize("compression", COMPRESSIONS)
def test_append_creates_missing_file(tmp_path, compression):
    _skip_without_codec(compression)
    path = tmp_path / "sub" / f"rows.jsonl{compression}"
    FileHandle.append([{"a": 1}], path, mkdir=True, durable=True, lock=True)
    assert FileHandle.load(path) == [{"a": 1}]


def test_appends_in_several_members(tmp_path, monkeypatch):
    monkeypatch.setattr(suthing.jsonl, "APPEND_MEMBER_BYTES", 16)
    path = tmp_path / "rows.jsonl.gz"
    rows = [{"i": i} for i in range(50)]
    assert append_jsonl(rows, path) == 50
    assert FileHandle.load(path) == rows


def test_plain_file_without_final_newline(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_bytes(b'{"i": 0}')
    FileHandle.append([{"i": 1}], path)
    assert FileHandle.load(path) == [{"i": 0}, {"i": 1}]


def test_write_jsonl_append_uses_the_same_path(tmp_path):
    path = tmp_path / "rows.jsonl.xz"
    write_jsonl([{"i": 0}], path)
    write_jsonl([{"i": 1}], path, append=True)
    assert list(iter_jsonl(path)) == [{"i": 0}, {"i": 1}]


@pytest.mark.parametrize("compression", ["", ".gz"])
@pytest.mark.parametrize("ext, sep", [(".csv", ","), (".tsv", "\t")])
def test_table_append_writes_header_once(tmp_path, compression, ext, sep):
    path = tmp_path / f"t{ext}{compression}"
    first = pd.DataFrame([[1, "x"]], columns=["a", "b"])
    second = pd.DataFrame([[2, "y"], [3, "z"]], columns=["a", "b"])
    assert FileHandle.append(first, path, index=False) == 1
    assert FileHandle.append(second, path, index=False) == 2
    loaded = FileHandle.load(path)
    pd.testing.assert_frame_equal(loaded, pd.concat([first, second], ignore_index=True))
    if not compression:
        assert path.read_text().count(f"a{sep}b") == 1


def test_table_append_refuses_another_header(tmp_path):
    path = tmp_path / "t.csv"
    FileHandle.append(pd.DataFrame([[1]], columns=["a"]), path, index=False)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="header"):
        FileHandle.append(pd.DataFrame([[1]], columns=["b"]), path, index=False)
    # the index column changes the header too
    with pytest.raises(ValueError, match="header"):
        FileHandle.append(pd.DataFrame([[1]], columns=["a"]), path)
    assert path.read_bytes() == before


def test_table_append_refuses_header_argument(tmp_path):
    with pytest.raises(TypeError, match="header"):
        FileHandle.append(
            pd.DataFrame([[1]], columns=["a"]), tmp_path / "t.csv", header=False
        )


@pytest.mark.parametrize("compression", ["", ".gz"])
def test_text_append(tmp_path, compression):
    path = tmp_path / f"notes.txt{compression}"
    FileHandle.dump("one\n", path)
    assert FileHandle.append("two\n", path) == 4
    assert FileHandle.load(path) == "one\ntwo\n"


@pytest.mark.parametrize("name", ["c.yaml", "c.json", "c.pkl", "c.env"])
def test_whole_document_formats_refuse_append(tmp_path, name):
    with pytest.raises(ValueError, match="cannot be appended"):
        FileHandle.append({"a": 1}, tmp_path / name)
    assert not (tmp_path / name).exists()


def test_append_refuses_a_lone_mapping(tmp_path):
    with pytest.raises(TypeError, match="iterable of rows"):
        FileHandle.append({"a": 1}, tmp_path / "rows.jsonl")


def test_encoding_error_after_a_member_rolls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(suthing.jsonl, "APPEND_MEMBER_BYTES", 8)
    path = tmp_path / "rows.jsonl.gz"
    FileHandle.dump([{"i": 0}], path)
    before = path.read_bytes()

    def rows():
        yield {"i": 1}  # written as its own member before the failure
        yield {"bad": object()}

    with pytest.raises(TypeError):
        FileHandle.append(rows(), path)
    assert path.read_bytes() == before


def test_failed_write_rolls_back(tmp_path, monkeypatch):
    path = tmp_path / "rows.jsonl.gz"
    FileHandle.dump([{"i": 0}], path)
    before = path.read_bytes()
    real_write = os.write

    def half_then_full_disk(fd, data):
        if len(data) > 1:
            return real_write(fd, bytes(data[: len(data) // 2]))
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(suthing.fs.os, "write", half_then_full_disk)
    with pytest.raises(OSError, match="No space"):
        FileHandle.append([{"i": i} for i in range(100)], path)
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert FileHandle.load(path) == [{"i": 0}]


def test_no_rollback_over_another_writers_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(suthing.jsonl, "APPEND_MEMBER_BYTES", 8)
    path = tmp_path / "rows.jsonl"

    def rows():
        yield {"i": 1}
        with open(path, "ab") as other:  # a concurrent writer without a lock
            other.write(b'{"other": true}\n')
        raise RuntimeError("producer failed")

    with pytest.raises(RuntimeError) as info:
        FileHandle.append(rows(), path)
    assert any("another writer" in note for note in info.value.__notes__)
    assert FileHandle.load(path) == [{"i": 1}, {"other": True}]


def _append_batches(path: str, worker: int, batches: int) -> None:
    for b in range(batches):
        rows = [{"w": worker, "b": b, "i": i} for i in range(5)]
        FileHandle.append(rows, path, lock=True)


def test_locked_appends_from_two_processes_stay_whole(tmp_path):
    path = str(tmp_path / "rows.jsonl.gz")
    ctx = multiprocessing.get_context("spawn")
    procs = [ctx.Process(target=_append_batches, args=(path, w, 100)) for w in range(2)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=120)
        assert p.exitcode == 0
    rows = FileHandle.load(path)
    assert len(rows) == 2 * 100 * 5
    for start in range(0, len(rows), 5):
        batch = rows[start : start + 5]
        assert len({(r["w"], r["b"]) for r in batch}) == 1
        assert [r["i"] for r in batch] == list(range(5))


def _torn(path: pathlib.Path) -> None:
    write_jsonl([{"i": 0}, {"i": 1}], path)
    append_jsonl([{"i": 2}], path)
    append_jsonl([{"i": 3}, {"i": 4}], path)
    os.truncate(path, path.stat().st_size - 5)


@pytest.mark.parametrize("compression", COMPRESSIONS)
def test_torn_tail_strict_raises(tmp_path, compression):
    _skip_without_codec(compression)
    path = tmp_path / f"rows.jsonl{compression}"
    _torn(path)
    with pytest.raises(ValueError, match="line"):
        FileHandle.load(path)


@pytest.mark.parametrize("compression", COMPRESSIONS)
def test_torn_tail_lenient_keeps_earlier_rows(tmp_path, compression, caplog):
    _skip_without_codec(compression)
    path = tmp_path / f"rows.jsonl{compression}"
    _torn(path)
    rows = [r["i"] for r in iter_jsonl(path, strict=False)]
    assert rows[:3] == [0, 1, 2]
    assert "skipping line" in caplog.text
    assert [r["i"] for r in FileHandle.load(path, strict=False)] == rows


def test_read_jsonl_reports_torn_member(tmp_path):
    path = tmp_path / "rows.jsonl.gz"
    _torn(path)
    rows, errors = read_jsonl(path)
    # Only the member's trailer is cut, so its rows still decode.
    assert [r["i"] for r in rows] == [0, 1, 2, 3, 4]
    assert len(errors) == 1
    assert "compressed member" in errors[0].message
