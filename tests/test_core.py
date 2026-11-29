from datetime import datetime, timedelta, timezone
from io import StringIO

import pytest

import smonitor
from smonitor.core.manager import get_manager
from smonitor.handlers.console import ConsoleHandler
from smonitor.handlers.memory import MemoryHandler


def test_import_smonitor():
    assert smonitor is not None


def test_configure_defaults_add_handler():
    manager = smonitor.configure(profile="user", strict_signals=False)
    assert manager is get_manager()
    assert manager._handlers


def test_emit_increments_counts():
    manager = get_manager()
    smonitor.configure(profile="user", strict_signals=False)
    start = manager.report()["warnings_total"]
    smonitor.emit("WARNING", "warn test")
    assert manager.report()["warnings_total"] == start + 1


def test_user_console_once_keeps_warnings_for_each_caller():
    code = "TEST-WARN-ONCE"
    memory = MemoryHandler()
    manager = smonitor.configure(
        profile="user",
        level="WARNING",
        handlers=[memory],
        codes={
            code: {
                "user_message": "An optional checker is unavailable.",
                "dev_message": "Checker unavailable in {caller}.",
                "user_console_once": True,
            }
        },
        event_buffer_size=10,
    )

    def warn_for(caller):
        smonitor.emit("WARNING", "", code=code, extra={"caller": caller})

    warn_for("before_console")
    user = StringIO()
    smonitor.configure(handlers=[ConsoleHandler(user), memory])
    warn_for("first")
    warn_for("second")
    assert user.getvalue().splitlines() == ["WARNING: An optional checker is unavailable."]

    technical = StringIO()
    smonitor.configure(profile="dev", handlers=[ConsoleHandler(technical), memory])
    warn_for("third")
    warn_for("fourth")
    assert "Checker unavailable in third." in technical.getvalue()
    assert "Checker unavailable in fourth." in technical.getvalue()

    later_user = StringIO()
    smonitor.configure(profile="user", handlers=[ConsoleHandler(later_user), memory])
    warn_for("fifth")
    assert later_user.getvalue() == ""

    callers = ["before_console", "first", "second", "third", "fourth", "fifth"]
    assert [event["extra"]["caller"] for event in memory.events] == callers
    assert [event["extra"]["caller"] for event in manager.recent_events()] == callers

    smonitor.emit("ERROR", "Checker failed.", code=code)
    smonitor.emit("ERROR", "Checker failed.", code=code)
    assert later_user.getvalue().splitlines() == ["ERROR: Checker failed."] * 2


def test_user_console_once_retries_failed_console_delivery():
    class UnavailableConsole(ConsoleHandler):
        def handle(self, event, *, profile):
            raise OSError("closed stream")

    code = "TEST-WARN-ONCE"
    stream = StringIO()
    smonitor.configure(
        profile="user",
        level="WARNING",
        handlers=[UnavailableConsole(), ConsoleHandler(stream)],
        codes={code: {"user_message": "Unavailable.", "user_console_once": True}},
    )
    smonitor.emit("WARNING", "", code=code)
    smonitor.emit("WARNING", "", code=code)
    assert stream.getvalue().splitlines() == ["WARNING: Unavailable."]


def test_user_console_once_retries_interrupted_console_delivery():
    class InterruptedConsole(ConsoleHandler):
        def handle(self, event, *, profile):
            raise KeyboardInterrupt

    code = "TEST-WARN-ONCE"
    manager = smonitor.configure(
        profile="user",
        level="WARNING",
        handlers=[InterruptedConsole()],
        codes={code: {"user_message": "Unavailable.", "user_console_once": True}},
    )
    with pytest.raises(KeyboardInterrupt):
        manager.emit("WARNING", "", code=code)

    stream = StringIO()
    smonitor.configure(handlers=[ConsoleHandler(stream)])
    manager.emit("WARNING", "", code=code)
    manager.emit("WARNING", "", code=code)
    assert stream.getvalue().splitlines() == ["WARNING: Unavailable."]


def test_user_console_once_uses_the_routed_warning_code():
    stream = StringIO()
    memory = MemoryHandler()
    manager = smonitor.configure(
        profile="user",
        level="WARNING",
        handlers=[ConsoleHandler(stream), memory],
        codes={
            "TEST-UNROUTED": {"user_message": "Original action.", "user_console_once": True},
            "TEST-FIRST": {"user_message": "First action.", "user_console_once": True},
            "TEST-SECOND": {"user_message": "Second action.", "user_console_once": True},
            "TEST-PLAIN": {"user_message": "Ordinary warning."},
        },
        routes=[
            {
                "when": {"source": "first"},
                "set": {"code": "TEST-FIRST", "message": "First action."},
            },
            {
                "when": {"source": "second"},
                "set": {"code": "TEST-SECOND", "message": "Second action."},
            },
            {
                "when": {"source": "plain"},
                "set": {"code": "TEST-PLAIN", "message": "Ordinary warning."},
            },
        ],
    )

    for _ in range(2):
        for caller in ("first", "second", "plain"):
            manager.emit("WARNING", "", code="TEST-UNROUTED", source=caller)

    assert stream.getvalue().splitlines() == [
        "WARNING: First action.",
        "WARNING: Second action.",
        "WARNING: Ordinary warning.",
        "WARNING: Ordinary warning.",
    ]
    assert [event["code"] for event in memory.events] == [
        "TEST-FIRST",
        "TEST-SECOND",
        "TEST-PLAIN",
    ] * 2


def test_event_fingerprint_is_stable_for_same_incident_shape():
    manager = smonitor.configure(profile="user", handlers=[], event_buffer_size=10)
    event_a = smonitor.emit(
        "WARNING",
        "retry first text",
        source="pkg.mod",
        code="W1",
        exception_type="TimeoutError",
        extra={"resource": "181l", "caller": "pkg.mod.fn"},
    )
    event_b = smonitor.emit(
        "WARNING",
        "retry second text",
        source="pkg.mod",
        code="W1",
        exception_type="TimeoutError",
        extra={"resource": "181l", "caller": "pkg.mod.fn"},
    )
    assert event_a["fingerprint"] == event_b["fingerprint"]
    report = manager.report()
    assert report["events_by_fingerprint"][event_a["fingerprint"]] >= 2


def test_runtime_identifiers_are_propagated_to_events_and_report():
    manager = smonitor.configure(
        profile="user",
        handlers=[],
        event_buffer_size=10,
        run_id="run-1",
        session_id="session-1",
        correlation_id="corr-default",
    )
    event = smonitor.emit("WARNING", "warn test", source="pkg.mod", code="W1")
    assert event["run_id"] == "run-1"
    assert event["session_id"] == "session-1"
    assert event["correlation_id"] == "corr-default"
    report = manager.report()
    assert report["run_id"] == "run-1"
    assert report["session_id"] == "session-1"


def test_events_include_stable_human_summary_block():
    smonitor.configure(profile="user", handlers=[], event_buffer_size=10)
    event = smonitor.emit(
        "WARNING",
        "download timed out",
        source="pkg.net",
        code="W1",
        extra={
            "hint": "Retry later.",
            "recommended_action": "retry",
            "next_step": "check-network",
        },
    )
    assert event["human_summary"] == {
        "level": "WARNING",
        "code": "W1",
        "message": "download timed out",
        "source": "pkg.net",
        "hint": "Retry later.",
        "recommended_action": "retry",
        "next_step": "check-network",
    }


def test_emit_correlation_id_override_wins_over_default():
    smonitor.configure(
        profile="user",
        handlers=[],
        event_buffer_size=10,
        run_id="run-2",
        session_id="session-2",
        correlation_id="corr-default",
    )
    event = smonitor.emit(
        "WARNING",
        "warn test",
        source="pkg.mod",
        code="W1",
        correlation_id="corr-explicit",
    )
    assert event["correlation_id"] == "corr-explicit"


def test_duplicate_policy_emit_summary_suppresses_repeated_fingerprints():
    memory = MemoryHandler(max_events=10)
    manager = smonitor.configure(
        profile="user",
        handlers=[memory],
        event_buffer_size=10,
        duplicate_policy="emit_summary",
    )
    manager._duplicate_state.clear()
    manager._duplicate_summaries.clear()
    smonitor.emit("WARNING", "first text", source="pkg.mod", code="W1")
    smonitor.emit("WARNING", "second text", source="pkg.mod", code="W1")
    assert len(memory.events) == 1
    summaries = manager.flush_duplicate_summaries()
    assert summaries[-1]["suppressed_count"] == 1
    assert summaries[-1]["total_occurrences"] == 2
    assert any(event["code"] == "SMONITOR-EVENT-DUPLICATE-SUMMARY" for event in memory.events)


def test_duplicate_policy_emit_every_n_emits_periodically():
    memory = MemoryHandler(max_events=10)
    manager = smonitor.configure(
        profile="user",
        handlers=[memory],
        event_buffer_size=10,
        duplicate_policy="emit_every_n",
        duplicate_every_n=3,
    )
    manager._duplicate_state.clear()
    manager._duplicate_summaries.clear()
    smonitor.emit("WARNING", "m1", source="pkg.mod", code="W1")
    smonitor.emit("WARNING", "m2", source="pkg.mod", code="W1")
    smonitor.emit("WARNING", "m3", source="pkg.mod", code="W1")
    smonitor.emit("WARNING", "m4", source="pkg.mod", code="W1")
    assert len([event for event in memory.events if event.get("code") == "W1"]) == 2
    report = manager.report()
    assert report["duplicate_summaries"][-1]["suppressed_count"] == 2


@pytest.mark.parametrize("policy", ["emit_summary", "emit_every_n"])
@pytest.mark.parametrize("code", [None, "W1"])
def test_duplicate_policy_admits_the_first_event_at_each_level(policy, code):
    memory = MemoryHandler(max_events=10)
    manager = smonitor.configure(
        profile="user",
        level="WARNING",
        handlers=[memory],
        duplicate_policy=policy,
        duplicate_every_n=3,
    )

    warning = smonitor.emit("WARNING", "retrying", source="pkg.read", code=code)
    failure = smonitor.emit("ERROR", "read failed", source="pkg.read", code=code)
    smonitor.emit("WARNING", "retrying", source="pkg.read", code=code)

    assert failure["fingerprint"] == warning["fingerprint"]
    assert [event["level"] for event in memory.events] == ["WARNING", "ERROR"]
    report = manager.report()
    assert report["errors_total"] == 1
    assert report["duplicate_summaries"][-1]["suppressed_count"] == 1
    assert report["duplicate_summaries"][-1]["level"] == "WARNING"


def test_duplicate_policy_distinguishes_uncoded_messages():
    memory = MemoryHandler(max_events=10)
    manager = smonitor.configure(
        profile="user",
        level="WARNING",
        handlers=[memory],
        duplicate_policy="emit_summary",
    )
    messages = ["retrying", "using cached data", "retrying"]

    events = [smonitor.emit("WARNING", message, source="pkg.read") for message in messages]

    assert len({event["fingerprint"] for event in events}) == 1
    assert [event["message"] for event in memory.events] == messages[:2]
    summaries = manager.flush_duplicate_summaries()
    assert len(summaries) == 1
    assert summaries[0]["total_occurrences"] == 2
    assert summaries[0]["last_message"] == "retrying"


@pytest.mark.parametrize("every_n", [0, 1])
def test_duplicate_policy_allows_every_event_without_tracking_groups(every_n):
    memory = MemoryHandler(max_events=10)
    manager = smonitor.configure(
        profile="user",
        level="WARNING",
        handlers=[memory],
        duplicate_policy="emit_every_n",
        duplicate_every_n=every_n,
    )
    for message in ["retrying", "retrying", "using another resource"]:
        smonitor.emit("WARNING", message, source="pkg.read")

    assert len(memory.events) == 3
    assert not manager._duplicate_state


@pytest.mark.parametrize("policy", ["emit_summary", "emit_every_n"])
def test_duplicate_policy_bounds_groups_and_finalizes_least_recent(policy, monkeypatch):
    monkeypatch.setattr("smonitor.core.manager._DUPLICATE_GROUP_LIMIT", 2)
    memory = MemoryHandler(max_events=10)
    manager = smonitor.configure(
        profile="user",
        level="WARNING",
        handlers=[memory],
        event_buffer_size=0,
        duplicate_policy=policy,
        duplicate_every_n=3,
    )

    def warn(message):
        smonitor.emit("WARNING", message, source="pkg.read")

    for message in ["active", "idle", "idle", "active", "fresh"]:
        warn(message)

    assert len(manager._duplicate_state) == 2
    assert [event["code"] for event in memory.events] == [
        None,
        None,
        "SMONITOR-EVENT-DUPLICATE-SUMMARY",
        None,
    ]
    eviction = memory.events[2]["extra"]
    assert eviction["last_message"] == "idle"
    assert eviction["suppressed_count"] == 1
    assert eviction["total_occurrences"] == 2

    flushed = manager.flush_duplicate_summaries()
    assert [summary["last_message"] for summary in flushed] == ["active"]
    assert [summary["last_message"] for summary in manager.report()["duplicate_summaries"]] == [
        "idle",
        "active",
    ]
    warn("idle")
    assert memory.events[-1]["message"] == "idle"
    assert len(manager._duplicate_state) == 2
    assert sum(event["code"] == "SMONITOR-EVENT-DUPLICATE-SUMMARY" for event in memory.events) == 2


def test_signal_records_call_and_context():
    manager = get_manager()
    smonitor.configure(profile="user", strict_signals=False)
    start_calls = manager.report()["calls_total"]

    @smonitor.signal
    def foo(x):
        smonitor.emit("INFO", "inside", source="test")
        return x

    assert foo(1) == 1
    assert manager.report()["calls_total"] == start_calls + 1


def test_args_summary_in_context():
    smonitor.configure(profile="user", strict_signals=False, args_summary=True)

    @smonitor.signal
    def bar(x, y=2):
        return smonitor.emit("INFO", "ctx", source="test")

    event = bar(1, y=3)
    context = event.get("context")
    assert context and context["frames"][0]["args"] is not None


def _assert_time_within_clock_read(before, parsed, after):
    # Frames round a float epoch to microseconds; datetime.now() supplies the bounds.
    quantization = timedelta(microseconds=1)
    assert before - quantization <= parsed <= after + quantization


def test_frame_time_bound_allows_only_one_microsecond_quantization():
    moment = datetime(2026, 9, 21, tzinfo=timezone.utc)
    tick = timedelta(microseconds=1)

    _assert_time_within_clock_read(moment, moment - tick, moment)
    _assert_time_within_clock_read(moment, moment + tick, moment)
    with pytest.raises(AssertionError):
        _assert_time_within_clock_read(moment, moment - 2 * tick, moment)
    with pytest.raises(AssertionError):
        _assert_time_within_clock_read(moment, moment + 2 * tick, moment)


def test_frame_time_is_iso_utc_in_emitted_context():
    """`context.frames[*].time` is a documented field; keep its shape stable.

    It is stored as an epoch float and rendered only here, so this guards the
    rendering rather than the storage.
    """
    smonitor.configure(profile="user", level="INFO", handlers=[])

    @smonitor.signal
    def timed():
        return smonitor.emit("INFO", "ctx", source="test")

    before = datetime.now(timezone.utc)
    frame = timed()["context"]["frames"][0]
    after = datetime.now(timezone.utc)

    assert isinstance(frame["time"], str)
    parsed = datetime.fromisoformat(frame["time"])
    assert parsed.tzinfo is not None
    _assert_time_within_clock_read(before, parsed, after)
    assert set(frame) == {"function", "module", "args", "time", "tags", "extra", "duration_ms"}


def test_profiling_records_timings():
    smonitor.configure(profile="user", strict_signals=False, profiling=True)

    @smonitor.signal
    def baz():
        return smonitor.emit("INFO", "ctx", source="test")

    baz()
    report = smonitor.report()
    assert report["timings"]
    assert any(key.endswith(".baz") for key in report["timings"])


def test_emitted_context_is_a_snapshot():
    """An emitted event must not keep mutating after handlers have run.

    A frame's `duration_ms` is only known once the decorated call returns, which
    is necessarily after any event emitted inside it. `context.frames` therefore
    reports `None` there — consistently, for the caller, the handlers, and the
    buffer alike. The duration is reported through `report()["timings"]`.
    """
    memory = MemoryHandler(max_events=5)
    smonitor.configure(
        profile="user", level="INFO", profiling=True, handlers=[memory], event_buffer_size=5
    )

    @smonitor.signal
    def baz():
        return smonitor.emit("INFO", "ctx", source="test")

    event = baz()

    returned = event["context"]["frames"][0]["duration_ms"]
    handled = memory.events[0]["context"]["frames"][0]["duration_ms"]
    buffered = smonitor.get_manager().recent_events()[0]["context"]["frames"][0]["duration_ms"]
    assert returned == handled == buffered is None


def test_level_threshold_filters_console_routing():
    memory = MemoryHandler(max_events=10)
    smonitor.configure(
        profile="user",
        strict_signals=False,
        level="WARNING",
        handlers=[memory],
        event_buffer_size=10,
    )

    smonitor.emit("DEBUG", "debug message", source="test")
    smonitor.emit("WARNING", "warning message", source="test")

    assert len(memory.events) == 1
    assert memory.events[0]["level"] == "WARNING"


def test_signal_exception_source_keeps_module_contract_compatibility():
    manager = smonitor.configure(
        profile="dev",
        strict_signals=True,
        signals={__name__: {"extra_required": ["source_module"]}},
        level="DEBUG",
        event_buffer_size=5,
    )

    @smonitor.signal
    def will_fail():
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        will_fail()

    events = manager.recent_events()
    assert events
    event = events[-1]
    assert event["source"].startswith(__name__ + ".")
    assert event["extra"]["source_module"] == __name__


def test_warning_coalescing_suppresses_repeated_events():
    memory = MemoryHandler(max_events=10)
    manager = smonitor.configure(
        profile="user",
        handlers=[memory],
        event_buffer_size=10,
        warning_coalesce_window_s=60.0,
    )
    manager._warning_coalesce_state.clear()
    smonitor.emit(
        "WARNING",
        "retry",
        source="pkg.mod",
        code="W1",
        extra={"resource": "181l", "caller": "pkg.mod.fn"},
    )
    smonitor.emit(
        "WARNING",
        "retry",
        source="pkg.mod",
        code="W1",
        extra={"resource": "181l", "caller": "pkg.mod.fn"},
    )
    assert len(memory.events) == 1
    report = manager.report()
    assert report["coalesced_warnings"][-1]["suppressed_count"] == 1


def test_warning_coalescing_finalizes_with_summary_event():
    memory = MemoryHandler(max_events=10)
    manager = smonitor.configure(
        profile="user",
        handlers=[memory],
        event_buffer_size=10,
        warning_coalesce_window_s=60.0,
    )
    manager._warning_coalesce_state.clear()
    manager._coalesced_warning_summaries.clear()
    smonitor.emit(
        "WARNING",
        "retry",
        source="pkg.mod",
        code="W1",
        extra={
            "resource": "181l",
            "caller": "pkg.mod.fn",
            "retry_attempt": 2,
            "retry_max": 5,
            "last_failure_reason": "timeout",
        },
    )
    smonitor.emit(
        "WARNING",
        "retry",
        source="pkg.mod",
        code="W1",
        extra={
            "resource": "181l",
            "caller": "pkg.mod.fn",
            "retry_attempt": 3,
            "retry_max": 5,
            "last_failure_reason": "timeout",
        },
    )

    summaries = manager.flush_coalesced_warnings()

    assert summaries[-1]["suppressed_count"] == 1
    assert summaries[-1]["total_occurrences"] == 2
    assert summaries[-1]["retry_attempt"] == 3
    assert summaries[-1]["retry_max"] == 5
    assert summaries[-1]["last_failure_reason"] == "timeout"
    assert any(event["code"] == "SMONITOR-WARNING-COALESCED" for event in memory.events)


def test_warning_coalescing_expired_window_emits_summary_before_reset(monkeypatch):
    memory = MemoryHandler(max_events=10)
    manager = smonitor.configure(
        profile="user",
        handlers=[memory],
        event_buffer_size=10,
        warning_coalesce_window_s=5.0,
    )
    manager._warning_coalesce_state.clear()
    manager._coalesced_warning_summaries.clear()
    moments = iter([10.0, 11.0, 20.5])
    monkeypatch.setattr("smonitor.core.manager.monotonic", lambda: next(moments))

    smonitor.emit("WARNING", "retry", source="pkg.mod", code="W1", extra={"resource": "181l"})
    smonitor.emit("WARNING", "retry", source="pkg.mod", code="W1", extra={"resource": "181l"})
    smonitor.emit("WARNING", "retry", source="pkg.mod", code="W1", extra={"resource": "181l"})

    summary_events = [
        event for event in memory.events if event["code"] == "SMONITOR-WARNING-COALESCED"
    ]
    assert summary_events
    assert summary_events[-1]["extra"]["suppressed_count"] == 1


def test_warning_coalescing_expires_idle_groups_on_a_different_event(monkeypatch):
    now = 100.0
    monkeypatch.setattr("smonitor.core.manager.monotonic", lambda: now)
    memory = MemoryHandler(max_events=20)
    manager = smonitor.configure(
        profile="user",
        level="INFO",
        handlers=[memory],
        warning_coalesce_window_s=5.0,
    )

    def retry(resource, attempt):
        smonitor.emit(
            "WARNING",
            "retry",
            source="pkg.read",
            code="W1",
            extra={"resource": resource, "retry_attempt": attempt},
        )

    retry("active", 1)
    now = 101.0
    retry("idle", 1)
    now = 102.0
    retry("idle", 2)
    now = 105.0
    retry("active", 2)

    now = 107.0
    smonitor.emit("INFO", "checkpoint", source="pkg.read")
    assert len(manager._warning_coalesce_state) == 2

    now = 108.0
    smonitor.emit("ERROR", "read failed", source="pkg.read")

    assert [group["resource"] for group in manager._warning_coalesce_state.values()] == ["active"]
    summaries = [event for event in memory.events if event["code"] == "SMONITOR-WARNING-COALESCED"]
    assert len(summaries) == 1
    assert summaries[0]["extra"]["resource"] == "idle"
    assert summaries[0]["extra"]["retry_attempt"] == 2
    assert summaries[0]["extra"]["suppressed_count"] == 1
    assert memory.events[-1]["level"] == "ERROR"

    retry("idle", 3)
    assert memory.events[-1]["code"] == "W1"
    assert memory.events[-1]["extra"]["resource"] == "idle"


def test_flush_coalesced_warnings_releases_expired_groups_only(monkeypatch):
    now = 100.0
    monkeypatch.setattr("smonitor.core.manager.monotonic", lambda: now)
    memory = MemoryHandler(max_events=20)
    manager = smonitor.configure(
        profile="user",
        level="WARNING",
        handlers=[memory],
        warning_coalesce_window_s=5.0,
    )
    for _ in range(2):
        smonitor.emit("WARNING", "idle", source="pkg.read")
    now = 104.0
    for _ in range(2):
        smonitor.emit("WARNING", "active", source="pkg.read")

    now = 106.0
    summaries = manager.flush_coalesced_warnings()

    assert [summary["message"] for summary in summaries] == ["idle", "active"]
    assert all(summary["suppressed_count"] == 1 for summary in summaries)
    assert [group["message"] for group in manager._warning_coalesce_state.values()] == ["active"]
    assert manager.flush_coalesced_warnings() == []

    delivered = len(memory.events)
    smonitor.emit("WARNING", "active", source="pkg.read")
    assert len(memory.events) == delivered
    smonitor.emit("WARNING", "idle", source="pkg.read")
    assert len(memory.events) == delivered + 1


def test_expired_summary_keeps_its_source_with_strict_signals(monkeypatch):
    now = 100.0
    monkeypatch.setattr("smonitor.core.manager.monotonic", lambda: now)
    memory = MemoryHandler(max_events=10)
    manager = smonitor.configure(
        profile="qa",
        level="WARNING",
        handlers=[memory],
        strict_signals=True,
        strict_schema=True,
        warning_coalesce_window_s=5.0,
        signals={"pkg.read": {"extra_required": ["read_stage"]}},
    )
    for _ in range(2):
        smonitor.emit(
            "WARNING",
            "retry",
            source="pkg.read",
            code="W1",
            extra={"read_stage": "fetch"},
        )

    now = 106.0
    smonitor.emit("ERROR", "analysis failed", source="pkg.analysis", code="E1")

    assert [event["code"] for event in memory.events] == ["W1", "SMONITOR-WARNING-COALESCED", "E1"]
    assert memory.events[1]["source"] == "pkg.read"
    assert manager.report()["errors_total"] == 1
