# Retrying a call

How do I run an operation again when it fails for a reason that may pass, such
as a dropped connection or a transaction that lost a conflict? `retry` calls
it until it succeeds, waiting longer after each failure:

```python
from suthing import retry

rows = retry(lambda: client.fetch(page), attempts=5)
```

The operation must be safe to run more than once. The last failure is raised
as is.

## Which failures to retry

By default every `Exception` is retried. Name the transient ones instead, so a
bug fails at once:

```python
def lost_a_conflict(exc: BaseException) -> bool:
    return isinstance(exc, DatabaseError) and "conflict" in str(exc).lower()


retry(lambda: session.run(query, rows=rows), attempts=6, should_retry=lost_a_conflict)
```

`KeyboardInterrupt` and other non-`Exception` errors always propagate.

## How long to wait

The default wait is exponential backoff with jitter: after failed attempt `n`,
`min(cap, base * factor ** (n - 1))` seconds times a random factor, which
spreads out clients that failed together. Tune it with `backoff`:

```python
from suthing import backoff

retry(call, attempts=8, delay=backoff(0.5, factor=2, cap=30))
```

A delay is any function of the attempt number and the exception, so a wait
the failure names itself, such as an HTTP `Retry-After`, stays with the
caller:

```python
def server_says(attempt: int, exc: BaseException) -> float:
    return float(getattr(exc, "retry_after", 0) or backoff()(attempt, exc))


retry(call, should_retry=is_throttled, delay=server_says)
```

## Logging retries

```python
import logging

log = logging.getLogger(__name__)
retry(
    call,
    on_retry=lambda n, exc, wait: log.warning(
        "attempt %d failed (%s); retrying in %.1fs", n, exc, wait
    ),
)
```

`retry` is synchronous; it does not wrap coroutines.
