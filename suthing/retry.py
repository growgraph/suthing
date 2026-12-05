"""Call a function again when it fails in a way worth retrying.

Synchronous only. The caller decides which failures are worth another try
(*should_retry*) and how long to wait (*delay*), so protocol details such as an
HTTP ``Retry-After`` header stay with the caller::

    def transient(exc: BaseException) -> bool:
        return isinstance(exc, ConnectionError)

    rows = retry(lambda: client.fetch(page), attempts=5, should_retry=transient)
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

#: Seconds to wait before the next attempt, given the number of the attempt
#: that just failed (``1`` for the first) and its exception.
Delay = Callable[[int, BaseException], float]


def backoff(
    base: float = 0.05,
    *,
    factor: float = 2.0,
    cap: float = 2.0,
    jitter: tuple[float, float] = (0.5, 1.5),
) -> Delay:
    """Exponential backoff with jitter, as a *delay* for :func:`retry`.

    After failed attempt ``n`` the wait is ``min(cap, base * factor ** (n - 1))``
    multiplied by a random factor drawn uniformly from *jitter*, which spreads
    out clients that failed together.

    Args:
        base: Wait after the first failure, before jitter, in seconds.
        factor: Growth per failed attempt.
        cap: Longest wait before jitter.
        jitter: Range of the random multiplier; ``(1.0, 1.0)`` disables it.

    Returns:
        The delay function.
    """
    low, high = jitter
    if not 0 <= low <= high:
        raise ValueError(f"jitter must satisfy 0 <= low <= high, got {jitter}")

    def delay(attempt: int, exc: BaseException) -> float:
        return min(cap, base * factor ** (attempt - 1)) * random.uniform(low, high)

    return delay


def _always(exc: BaseException) -> bool:
    return True


def retry(
    call: Callable[[], T],
    *,
    attempts: int = 3,
    should_retry: Callable[[BaseException], bool] = _always,
    delay: Delay | None = None,
    on_retry: Callable[[int, BaseException, float], object] | None = None,
    sleep: Callable[[float], object] = time.sleep,
) -> T:
    """Run *call*, trying again after an exception *should_retry* accepts.

    Only :class:`Exception` subclasses are retried; ``KeyboardInterrupt`` and
    other ``BaseException`` subclasses always propagate. The last failure, or
    the first one *should_retry* rejects, is raised as is.

    Args:
        call: The operation, without arguments (wrap it in a ``lambda`` or
            :func:`functools.partial`). It must be safe to run more than once.
        attempts: Total number of calls, at least 1.
        should_retry: Whether a failure is worth another attempt.
        delay: Wait before the next attempt (see :data:`Delay`); defaults to
            :func:`backoff` with its defaults.
        on_retry: Called as ``on_retry(attempt, exc, seconds)`` before each
            wait, e.g. to log it.
        sleep: Waits; replace it in tests.

    Returns:
        What *call* returns.

    Raises:
        ValueError: If *attempts* is less than 1.
    """
    if attempts < 1:
        raise ValueError(f"attempts must be at least 1, got {attempts}")
    wait = delay if delay is not None else backoff()
    for attempt in range(1, attempts + 1):
        try:
            return call()
        except Exception as exc:
            if attempt == attempts or not should_retry(exc):
                raise
            seconds = wait(attempt, exc)
            if on_retry is not None:
                on_retry(attempt, exc, seconds)
            sleep(seconds)
    raise AssertionError("unreachable")  # pragma: no cover
