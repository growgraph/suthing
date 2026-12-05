# Timing and profiling

How long did that take, and where does the time go? `Timer` measures one block
or function; `Profiler` collects timings of decorated functions across a run.

## Time a block

```python
from suthing import Timer

with Timer() as t:
    load_everything()
print(t.elapsed_str)  # "1 min 12.4 sec"
print(t.elapsed_ms)  # 72400
```

`elapsed` is live inside the block and frozen when it exits. Give the timer a
label and a log function to report on exit:

```python
import logging

with Timer("ingest", log=logging.getLogger(__name__).info):
    ingest()
# INFO ingest: 3.2 sec
```

As a decorator, `@Timer("load")` reports each call. The same instance is
reused, so it is not safe for recursive or concurrent calls.

## Profile a run

Decorate functions with `profiled`. They are timed only while a `Profiler` is
active and cost one context-variable lookup otherwise, so the decorator can
stay in production code:

```python
from suthing import Profiler, profiled


@profiled(key_args="batch_size")
def ingest(rows, batch_size=100): ...


with Profiler() as prof:
    ingest(rows, batch_size=50)
    ingest(rows, batch_size=500)

for key, stats in prof.summary().items():
    print(key, stats.count, stats.mean, stats.max)
# ingest(batch_size=50) 1 ...
# ingest(batch_size=500) 1 ...
```

`key_args` splits the statistics by argument value; without it, all calls of a
function share one key. The active profiler follows `async` tasks. A thread
starts without one unless it runs in a copied context
(`contextvars.copy_context().run`).

## Timestamps and durations

```python
from suthing import format_duration, utc_now_iso

utc_now_iso()  # "2026-01-02T10:15:00+00:00"
utc_now_iso("milliseconds")  # "2026-01-02T10:15:00.123+00:00"
format_duration(90.5)  # "1 min 30.5 sec"
```
