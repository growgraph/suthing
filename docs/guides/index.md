# Guides

One page per task. Each starts with the question it answers.

| Guide | The question |
|---|---|
| [Reading and writing files](files.md) | How do I read and write a file without caring about its format or compression? |
| [Appending to a file](appending.md) | How do I add records to a log, even a gzipped one, without rewriting it? |
| [Writing a file safely](safe_writes.md) | How do I write a file that no reader ever sees half-written? |
| [Stable hashes and cache keys](hashing.md) | How do I turn a value into a key that stays the same across runs? |
| [Retrying a call](retrying.md) | How do I run an operation again when it fails for a reason that may pass? |
| [Caching results on disk](caching.md) | How do I keep the results of expensive calls between runs? |
| [Timing and profiling](timing.md) | How long did that take, and where does the time go? |
| [Comparing nested structures](comparing.md) | Where exactly do these two structures differ? |
| [Small helpers](helpers.md) | Nested values, batches, slugs, JSON conversion, environment flags and logging. |
