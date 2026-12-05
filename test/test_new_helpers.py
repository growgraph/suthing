import hashlib
import json
import multiprocessing
import os
import stat
import time
from collections.abc import Mapping
from typing import Any

import pytest

from suthing import (
    FileHandle,
    JsonDiskCache,
    atomic_write,
    backoff,
    canonical_json,
    file_lock,
    get_path,
    retry,
    stable_hash,
    write_jsonl,
)
from suthing.jsonl import encode_jsonl_row, json_text

VALUES: list[Any] = [
    {"b": 1, "a": "é ü 中文", "n": [1, 2.5, None, True]},
    {"z": {"y": {"x": "plain"}}, "a": []},
    ["mixed", {"k": "ß"}],
]


# --- JSON options -------------------------------------------------------------


@pytest.mark.parametrize("value", VALUES)
def test_canonical_json_ensure_ascii_matches_the_usual_expression(value):
    for ascii_ in (True, False):
        expected = json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=ascii_
        )
        assert canonical_json(value, ensure_ascii=ascii_) == expected
        digest = hashlib.sha256(expected.encode("utf-8")).hexdigest()
        assert stable_hash(value, ensure_ascii=ascii_) == digest
        assert stable_hash(value, ensure_ascii=ascii_, length=32) == digest[:32]


def test_stable_hash_default_is_unchanged():
    value = {"a": "é"}
    assert stable_hash(value) == stable_hash(value, ensure_ascii=True)
    assert stable_hash(value) != stable_hash(value, ensure_ascii=False)


@pytest.mark.parametrize("value", VALUES)
def test_json_text_options_match_json_dumps(value):
    for sort_keys in (False, True):
        for ascii_ in (False, True):
            for indent in (None, 2):
                assert json_text(
                    value, indent=indent, sort_keys=sort_keys, ensure_ascii=ascii_
                ) == json.dumps(
                    value, indent=indent, sort_keys=sort_keys, ensure_ascii=ascii_
                )


def test_jsonl_options_reach_every_writer(tmp_path):
    rows = [{"b": 1, "a": "é"}]
    line = json.dumps(rows[0], sort_keys=True, ensure_ascii=True) + "\n"
    assert encode_jsonl_row(rows[0], sort_keys=True, ensure_ascii=True) == line.encode()
    write_jsonl(rows, tmp_path / "w.jsonl", sort_keys=True, ensure_ascii=True)
    assert (tmp_path / "w.jsonl").read_text() == line
    FileHandle.append(rows, tmp_path / "a.jsonl", sort_keys=True, ensure_ascii=True)
    assert (tmp_path / "a.jsonl").read_text() == line
    FileHandle.dump(rows, tmp_path / "d.jsonl", sort_keys=True, ensure_ascii=True)
    assert (tmp_path / "d.jsonl").read_text() == line
    assert (
        FileHandle.dumps(rows, how="jsonl", sort_keys=True)
        == (json.dumps(rows[0], sort_keys=True, ensure_ascii=False) + "\n").encode()
    )


def test_json_dump_options(tmp_path):
    value = {"b": 1, "a": "é"}
    path = FileHandle.dump(value, tmp_path / "f.json", sort_keys=True, indent=1)
    assert (
        path.read_text()
        == json.dumps(value, sort_keys=True, indent=1, ensure_ascii=False) + "\n"
    )
    assert (
        FileHandle.dumps(value, how="json")
        == (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()
    )


def test_jsonl_refuses_indent():
    with pytest.raises(TypeError, match="indent"):
        FileHandle.dumps([{}], how="jsonl", indent=2)


# --- retry --------------------------------------------------------------------


class Flaky:
    def __init__(self, failures: int, exc: type[Exception] = ConnectionError):
        self.failures, self.exc, self.calls = failures, exc, 0

    def __call__(self) -> str:
        self.calls += 1
        if self.calls <= self.failures:
            raise self.exc(f"failure {self.calls}")
        return "done"


def test_retry_until_success_with_backoff_waits():
    waits: list[float] = []
    seen: list[tuple[int, str, float]] = []
    call = Flaky(2)
    result = retry(
        call,
        attempts=3,
        delay=backoff(0.1, factor=3, jitter=(1.0, 1.0)),
        on_retry=lambda n, e, s: seen.append((n, str(e), s)),
        sleep=waits.append,
    )
    assert result == "done"
    assert call.calls == 3
    assert waits == pytest.approx([0.1, 0.3])
    assert [(n, e) for n, e, _ in seen] == [(1, "failure 1"), (2, "failure 2")]


def test_retry_raises_the_last_failure():
    call = Flaky(5)
    with pytest.raises(ConnectionError, match="failure 3"):
        retry(call, attempts=3, sleep=lambda s: None)
    assert call.calls == 3


def test_retry_stops_on_a_failure_not_worth_retrying():
    call = Flaky(5, exc=ValueError)
    with pytest.raises(ValueError, match="failure 1"):
        retry(
            call,
            should_retry=lambda e: isinstance(e, ConnectionError),
            sleep=lambda s: None,
        )
    assert call.calls == 1


def test_retry_never_swallows_keyboard_interrupt():
    def interrupted() -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        retry(interrupted, attempts=5, sleep=lambda s: None)


def test_delay_can_honour_the_failure():
    class Throttled(Exception):
        retry_after = 7.0

    call = Flaky(1, exc=Throttled)
    waits: list[float] = []
    retry(call, delay=lambda n, e: getattr(e, "retry_after", 0.0), sleep=waits.append)
    assert waits == [7.0]


def test_backoff_caps_and_jitters():
    delay = backoff(1.0, factor=10, cap=5.0, jitter=(0.5, 1.5))
    for attempt in range(1, 6):
        d = delay(attempt, RuntimeError())
        assert (
            0.5 * min(5.0, 10 ** (attempt - 1))
            <= d
            <= 1.5 * min(5.0, 10 ** (attempt - 1))
        )
    with pytest.raises(ValueError):
        backoff(jitter=(2.0, 1.0))
    with pytest.raises(ValueError):
        retry(lambda: None, attempts=0)


# --- exclusive and permissions -----------------------------------------------


def test_exclusive_write_creates_once(tmp_path):
    path = tmp_path / "claim"
    atomic_write(path, "first", exclusive=True)
    with pytest.raises(FileExistsError):
        atomic_write(path, "second", exclusive=True)
    assert path.read_text() == "first"
    assert [p.name for p in tmp_path.iterdir()] == ["claim"]  # no temporary left


def _claim(path: str, who: int, results) -> None:
    try:
        atomic_write(path, str(who), exclusive=True)
        results.put(who)
    except FileExistsError:
        results.put(-1)


def test_exclusive_write_has_one_winner(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    results = ctx.Queue()
    path = str(tmp_path / "claim")
    procs = [ctx.Process(target=_claim, args=(path, i, results)) for i in range(4)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=60)
    outcomes = sorted(results.get(timeout=10) for _ in procs)
    winners = [o for o in outcomes if o >= 0]
    assert len(winners) == 1
    assert (tmp_path / "claim").read_text() == str(winners[0])


def test_permissions_are_set(tmp_path):
    path = tmp_path / "secret"
    path.write_text("old")
    os.chmod(path, 0o644)
    atomic_write(path, "new", permissions=0o600)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    atomic_write(path, "newer")  # keeps what it finds
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


# --- file_lock ----------------------------------------------------------------


def _hold_lock(path: str, ready, release) -> None:
    with file_lock(path):
        ready.set()
        release.wait(30)


def test_file_lock_excludes_another_process_and_times_out(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    ready, release = ctx.Event(), ctx.Event()
    lock = str(tmp_path / "data.lock")
    holder = ctx.Process(target=_hold_lock, args=(lock, ready, release))
    holder.start()
    try:
        assert ready.wait(30)
        start = time.monotonic()
        with pytest.raises(TimeoutError), file_lock(lock, timeout=0.2):
            pass
        assert time.monotonic() - start >= 0.2
    finally:
        release.set()
        holder.join(30)
    with file_lock(lock, timeout=5) as held:
        assert held.exists()


def test_file_lock_excludes_another_thread(tmp_path):
    import threading

    lock = tmp_path / "t.lock"
    got: list[bool] = []
    with file_lock(lock):

        def other() -> None:
            try:
                with file_lock(lock, timeout=0):
                    got.append(True)
            except TimeoutError:
                got.append(False)

        t = threading.Thread(target=other)
        t.start()
        t.join()
    assert got == [False]


# --- get_path -----------------------------------------------------------------


def _graflo_get_at_path(obj: object, path: str | None) -> object | None:
    """The getter graflo uses today, copied to pin equal results."""
    if path is None:
        return None
    data: object = obj
    for part in path.split("."):
        if isinstance(data, Mapping):
            data = data.get(part)
        elif isinstance(data, list):
            try:
                data = data[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
        if data is None:
            return None
    return data


DOC = {
    "a": {"b": [{"c": 1}, {"c": None}], "n": None, "s": "text"},
    "list": [0, [1, 2]],
    "dot.key": 3,
}
PATHS = [
    "a.b.0.c",
    "a.b.1.c",
    "a.b.5.c",
    "a.b.x",
    "a.n.z",
    "a.s.0",
    "list.1.0",
    "list.-1.1",
    "missing",
    "a",
    "dot.key",
]


@pytest.mark.parametrize("path", PATHS)
def test_get_path_matches_graflo_for_json_data(path):
    assert get_path(DOC, path) == _graflo_get_at_path(DOC, path)


def test_get_path_default_and_segments():
    assert get_path(DOC, "a.b.5.c", default="-") == "-"
    assert get_path(DOC, ["dot.key"]) == 3
    assert get_path(DOC, ["a", "b", 0, "c"]) == 1
    assert get_path({"t": (1, 2)}, "t.1") == 2


# --- JsonDiskCache ------------------------------------------------------------


def test_cache_round_trip_and_layout(tmp_path):
    cache = JsonDiskCache(tmp_path / "c")
    key = stable_hash({"q": "é"})
    assert cache.get(key) is None
    assert key not in cache
    cache.set(key, {"answer": [1, "é"]})
    assert cache.get(key) == {"answer": [1, "é"]}
    assert key in cache
    assert cache.path(key) == tmp_path / "c" / key[:2] / f"{key}.json"
    assert list(cache) == [key]
    cache.delete(key)
    assert cache.get(key, default="gone") == "gone"


def test_cache_stores_none_distinctly(tmp_path):
    cache = JsonDiskCache(tmp_path, fanout=0)
    cache.set("k", None)
    assert "k" in cache
    assert cache.get("k", default="absent") is None
    assert cache.path("k") == tmp_path / "k.json"


@pytest.mark.parametrize("bad", ["", "../x", "a/b", "a.b", "é"])
def test_cache_refuses_unsafe_keys(tmp_path, bad):
    with pytest.raises(ValueError, match="cache key"):
        JsonDiskCache(tmp_path).set(bad, 1)
