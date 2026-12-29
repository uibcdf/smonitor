"""Only private, read-only consumers may borrow manager history."""

import pytest

import smonitor


@pytest.mark.parametrize("view", ["recent", "report", "events", "triage"])
def test_public_snapshots_do_not_rewrite_history(view):
    manager = smonitor.configure(handlers=[], event_buffer_size=4)
    manager.emit(
        "ERROR",
        "demo",
        code="FIRST",
        extra={"options": {"values": [1]}, "recommended_action": "inspect"},
    )
    original = manager.report()["events_by_fingerprint"]
    if view == "recent":
        (row,) = manager.recent_events(1)
    elif view == "report":
        (row,) = smonitor.report()["blocking_incidents"]
    elif view == "events":
        (row,) = smonitor.collect_bundle()["events"]
    else:
        (row,) = smonitor.collect_bundle(include_events=False)["triage"]["actionable_incidents"]
    row["code"] = "CHANGED"
    row["extra"]["options"]["values"].append(2)
    row["human_summary"]["message"] = "edited"
    assert manager.report()["events_by_code"] == {"FIRST": 1}
    assert manager.report()["events_by_fingerprint"] == original
    event = manager.recent_events()[0]
    assert event["extra"]["options"]["values"] == [1]
    assert event["human_summary"]["message"] == "demo"


def test_report_detaches_timeline_and_summary_rows():
    manager = smonitor.configure(handlers=[], event_buffer_size=8, warning_coalesce_window_s=60)
    manager.record_timing("sample", 3, meta={"samples": [1]}, tags=["io"])
    for _ in range(2):
        manager.emit("WARNING", "sample", code="SMONITOR-SIGNAL-SLOW", tags=["slow"])
    report = smonitor.collect_bundle()["report"]
    report["timeline"][0]["meta"]["samples"].clear()
    report["timeline"][0]["tags"].clear()
    report["coalesced_warnings"][0]["message"] = "edited"
    report["slow_signals_recent"][0]["signal_tags"].clear()
    fresh = manager.report()
    assert fresh["timeline"][0]["meta"]["samples"] == [1]
    assert fresh["timeline"][0]["tags"] == ["io"]
    assert fresh["coalesced_warnings"][0]["message"] == "sample"
    assert fresh["slow_signals_recent"][0]["signal_tags"] == ["slow"]


def test_bundle_cannot_edit_live_catalogs_or_routes():
    manager = smonitor.configure(
        handlers=[],
        codes={"T": {"message": "demo"}},
        signals={"lib.fn": {"codes": ["T"]}},
        routes=[{"set_extra": {"expected": True}}],
    )
    config = {"SMONITOR": {"level": "WARNING"}}
    bundle = smonitor.collect_bundle(project_config=config)
    bundle["codes"]["T"]["message"] = "edited"
    bundle["signals"]["lib.fn"]["codes"].clear()
    bundle["policy"]["routes"][0]["set_extra"]["expected"] = False
    bundle["project_config"]["SMONITOR"].clear()
    assert manager.get_codes()["T"]["message"] == "demo"
    assert manager.get_signals()["lib.fn"]["codes"] == ["T"]
    assert manager.emit("WARNING", "test")["extra"]["expected"] is True
    assert config["SMONITOR"]["level"] == "WARNING"


def test_unselected_or_redacted_payloads_are_not_copied_for_readers():
    copied = []

    class Probe:
        def __deepcopy__(self, memo):
            copied.append(True)
            return Probe()

    manager = smonitor.configure(handlers=[], event_buffer_size=4)
    manager.emit("WARNING", "first", extra={"probe": Probe()})
    manager.emit("WARNING", "second")
    assert copied == [True]
    manager.recent_events(1)
    manager.report()
    smonitor.collect_bundle(max_events=1)
    smonitor.collect_identity_bundle()
    manager.emit("ERROR", "third", extra={"probe": Probe()})
    smonitor.collect_bundle(redact_fields=["extra.probe"])
    smonitor.collect_bundle(drop_extra=True)
    assert copied == [True, True]


def test_shared_values_and_cycles_are_local_to_one_snapshot():
    manager = smonitor.configure(handlers=[], event_buffer_size=1)
    shared = {"values": [1]}
    shared["self"] = shared
    manager.emit("WARNING", "demo", extra={"first": shared, "second": shared})
    shared["values"].append(2)
    row = manager.recent_events()[0]["extra"]
    assert row["first"] is row["second"] is row["first"]["self"]
    assert row["first"]["values"] == [1]
    row["second"]["values"].clear()
    assert manager.recent_events()[0]["extra"]["first"]["values"] == [1]


def test_copy_preserves_custom_dictionary_keys_and_shared_tuple_members():
    manager = smonitor.configure(handlers=[], event_buffer_size=1)
    shared = [1]
    payload = {("compound", 2): (shared,), "alias": shared}
    manager.emit("WARNING", "demo", extra={"nested": payload})
    first = manager.recent_events()[0]["extra"]["nested"]
    assert first[("compound", 2)][0] is first["alias"]
    first["alias"].append(2)
    assert manager.recent_events()[0]["extra"]["nested"] == payload


def test_a_value_that_refuses_a_second_copy_is_masked_without_rendering():
    class Once:
        def __init__(self, stored=False):
            self.stored = stored

        def __deepcopy__(self, memo):
            if self.stored:
                raise TypeError
            return Once(stored=True)

        def __str__(self):
            raise AssertionError("must not stringify a failed copy")

    manager = smonitor.configure(handlers=[], event_buffer_size=1)
    manager.emit("ERROR", "demo", code="FIRST", extra={"opaque": Once(), "visible": 1})
    bundle = smonitor.collect_bundle()
    for event in (
        manager.recent_events()[0],
        smonitor.report()["blocking_incidents"][0],
        bundle["events"][0],
        bundle["triage"]["blocking_incidents"][0],
    ):
        assert event["extra"]["opaque"] == "***"
        assert event["extra"]["visible"] == 1
        assert event["code"] == "FIRST"
    assert "event_retention_failures" not in bundle["report"]


def test_read_copy_does_not_hold_the_buffer_lock():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    copying, resume = Event(), Event()

    class PauseOnRead:
        def __deepcopy__(self, memo):
            copying.set()
            return "copied" if resume.wait(5) else "timed out"

    class Initial:
        def __deepcopy__(self, memo):
            return PauseOnRead()

    manager = smonitor.configure(handlers=[], event_buffer_size=1)
    manager.emit("ERROR", "first", extra={"payload": Initial()})
    with ThreadPoolExecutor(max_workers=2) as pool:
        reader = pool.submit(smonitor.collect_bundle)
        try:
            assert copying.wait(3)
            pool.submit(manager.emit, "ERROR", "next").result(timeout=3)
        finally:
            resume.set()
        bundle = reader.result(timeout=3)
    assert bundle["events"][0]["extra"]["payload"] == "copied"
    assert bundle["report"]["blocking_incidents"][0]["message"] == "first"
    assert manager.recent_events()[0]["message"] == "next"


@pytest.mark.parametrize("coalesce", [True, False])
def test_flushed_summaries_are_detached_from_future_reports(coalesce):
    manager = smonitor.configure(
        handlers=[],
        warning_coalesce_window_s=60 if coalesce else 0,
        duplicate_policy="off" if coalesce else "emit_summary",
    )
    for _ in range(2):
        manager.emit("WARNING", "demo", code="EXAMPLE")
    if coalesce:
        (summary,) = manager.flush_coalesced_warnings()
        key = "coalesced_warnings"
    else:
        (summary,) = manager.flush_duplicate_summaries()
        key = "duplicate_summaries"
    summary["code"] = "CHANGED"
    assert manager.report()[key][0]["code"] == "EXAMPLE"
