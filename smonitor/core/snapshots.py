"""Detach selected diagnostic payloads before returning them to readers."""

from copy import deepcopy

_SCALARS = frozenset({str, int, float, bool, bytes, type(None)})


def snapshot(value, memo=None, *, strict=False):
    """Copy ordinary diagnostic containers and honor custom copy hooks.

    Retention uses strict mode so a failed copy leaves the buffer intact.
    A retained value can refuse a later copy. Mask it without rendering it
    or sharing it with a reader.
    """
    if memo is None:
        memo = {}
    identity = id(value)
    if identity in memo:
        return memo[identity]
    kind = type(value)
    if kind is dict:
        # Event dictionaries normally have string keys and mostly scalar
        # values. Copy the table once and visit only mutable children.
        result = value.copy()
        memo[identity] = result
        for key, item in value.items():
            if type(key) is not str and type(key) not in _SCALARS:
                del result[key]
                key = snapshot(key, memo, strict=strict)
            elif type(item) in _SCALARS:
                continue
            result[key] = snapshot(item, memo, strict=strict)
    elif kind is list:
        result = []
        memo[identity] = result
        for item in value:
            result.append(item if type(item) in _SCALARS else snapshot(item, memo, strict=strict))
    else:
        try:
            result = deepcopy(value, memo)
        except Exception:
            if strict:
                raise
            result = memo[identity] = "***"
    return result


def detach_report(report, memo=None):
    """Copy borrowed rows only. Counters and rankings already belong to this report."""
    if memo is None:
        memo = {}
    for key in (
        "blocking_incidents",
        "actionable_incidents",
        "slow_signals_recent",
        "coalesced_warnings",
        "duplicate_summaries",
        "redundant_conversions_recent",
        "profiling_meta",
    ):
        if report[key]:
            report[key] = snapshot(report[key], memo)
    return report
