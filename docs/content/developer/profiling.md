# Profiling

When `profiling=True`, SMonitor records durations per decorated frame and aggregates timing stats in `report()`.

## Decorator-based timing

```python
import smonitor

smonitor.configure(profiling=True)

@smonitor.signal
def work():
    return 1
```

## Manual spans

```python
from smonitor.profiling import span

with span("data_loading", source="database"):
    pass
```

## Sampling and buffer

```python
smonitor.configure(
    profiling=True,
    profiling_sample_rate=0.1,
    profiling_buffer_size=200,
)
```

`profiling_buffer_size` controls how many of the newest entries appear in the
timeline. Changes apply immediately. A size of zero clears the timeline and
stops storing entries. Summaries in `timings_by_tag` use the retained timeline.

## Reading timing summaries

Each function or span in `report()["timings"]` has a `count` and `max_ms` across
all its recorded durations. The `p50_ms` and `p95_ms` fields use up to 1,024 of
its most recent recorded durations. The `sample_count` field gives the number
used for those percentiles. When it equals `count`, the percentiles cover the
entire series. The same fields appear in `most_expensive_entries`.

Reports and rich bundles reuse the per-series percentiles until another
sample arrives for that series. A report still returns a fresh timing row
with the current counts and session maximum. Tag timings use the
retained timeline.

`timings_by_module` sums the counts and uses the largest percentile and maximum
from its individual timing series. Timing summaries are available with any
timeline size. Use stable span names to reuse timing series across calls.

## Export timeline

```python
from smonitor.profiling import export_timeline

export_timeline("timeline.json", format="json")
```

## Scoped observation

SMonitor 0.23.0 adds selected-call observation and Linux process-family samples.
The [observation contract](observation.md) describes identity, threads, clocks,
coverage bounds and resource ownership.

To investigate a slow span, [discover functions by package](observation.md#discover-functions-by-package)
or select functions directly. Then
[measure repeated work](observation.md#find-repeated-work-in-sentinel).
Choose [per-call clocks](observation.md#choose-what-to-measure) before capture.
Start with `mode="counts"` for repeated work. Select `"wall"` for latency or
`"cpu"` for thread CPU time. The default records both clocks.
