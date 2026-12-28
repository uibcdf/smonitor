import asyncio
import json
from contextvars import copy_context
from threading import Thread

import pytest

import smonitor as sm
from smonitor.handlers import MemoryHandler


@pytest.fixture
def manager():
    return sm.configure(
        handlers=[MemoryHandler()],
        capture_logging=False,
        capture_warnings=False,
        event_buffer_size=20,
        level="INFO",
        codes={"DEMO-W": {"message": "private warning"}, "DEMO-E": {"message": "private error"}},
        signals={"demo.run": {}},
    )


def observe(operation_id="op", **kwargs):
    return sm.observe_diagnostics(operation_id=operation_id, providers=["demo"], **kwargs)


def test_selected_delivery_after_filters_survives_handler_replacement(manager):
    first = MemoryHandler()
    manager.configure(
        handlers=[first],
        filters=[{"when": {"code": "DEMO-E"}, "drop": True}],
    )
    previous_config = manager.config
    with observe() as capture:
        manager.emit("ERROR", "", source="demo.run", code="DEMO-E")
        assert capture.snapshot()["events"] == []
        assert manager.config is previous_config
        manager.emit("WARNING", "", source="demo.run", code="DEMO-W")
        second = MemoryHandler()
        manager.configure(handlers=[second], routes=[{"send_to": ["console"]}])
        manager.emit("WARNING", "", source="demo.unregistered", code="DEMO-W")
        manager.configure(
            handlers=[],
            routes=[{"set": {"source": "demo.run", "code": "DEMO-E", "level": "CRITICAL"}}],
        )
        manager.emit("WARNING", "", source="other.run", code="DEMO-W")
    assert capture.snapshot() == {
        "operation_id": "op",
        "coverage": "complete",
        "monitoring_disabled": False,
        "overflow": 0,
        "events": [
            {"source": "demo.run", "code": "DEMO-W", "level": "WARNING"},
            {"source": "demo", "code": "DEMO-W", "level": "WARNING"},
            {"source": "demo.run", "code": "DEMO-E", "level": "CRITICAL"},
        ],
    }
    assert len(first.events) == 1 and not second.events
    assert not manager._handlers
    assert len(manager.recent_events()) == 4


def test_only_approved_fields_and_catalog_entries_survive(manager):
    with observe(sources=["demo.exception"], codes=["DEMO-E"]) as capture:
        for level, source, code in [
            ("INFO", "demo.run", "DEMO-E"),
            ("ERROR", "demo.run", "DEMO-W"),
            ("ERROR", "demo.run", "private-unknown"),
            ("ERROR", "demo2.private", "DEMO-E"),
            ("ERROR", None, "DEMO-E"),
            ("ERROR", "demo.exception", "DEMO-E"),
            ("ERROR", "demo.private", "DEMO-E"),
        ]:
            manager.emit(level, "private", source=source, code=code, extra={"private": "private"})
    result = capture.snapshot()
    assert result["events"] == [
        {"source": "demo.exception", "code": "DEMO-E", "level": "ERROR"},
        {"source": "demo", "code": "DEMO-E", "level": "ERROR"},
    ]
    assert "private" not in json.dumps(result)
    result["events"][0]["code"] = "mutated"
    assert capture.snapshot()["events"][0]["code"] == "DEMO-E"
    with observe() as all_codes:
        manager.emit("ERROR", "private", source="demo.run", code="private-unknown")
    assert all_codes.snapshot()["events"] == []


def test_nested_observation_survives_original_exception_and_late_context(manager):
    original = RuntimeError("private")
    with observe("parent") as outer:
        with pytest.raises(RuntimeError) as caught:
            with observe("child") as inner, sm.diagnostic_scope():
                manager.emit("ERROR", "private", code="DEMO-E", source="demo.run")
                inherited = copy_context()
                raise original
        assert caught.value is original
        inherited.run(manager.emit, "ERROR", "late", code="DEMO-E", source="demo.run")
        manager.emit("WARNING", "", code="DEMO-W", source="demo.run")
    manager.emit("ERROR", "", code="DEMO-E", source="demo.run")
    assert [event["code"] for event in outer.snapshot()["events"]] == ["DEMO-W"]
    assert [event["code"] for event in inner.snapshot()["events"]] == ["DEMO-E"]
    assert "private" not in json.dumps(inner.snapshot())


def test_simultaneous_tasks_keep_operation_association(manager):
    async def run(operation, code):
        with observe(operation) as capture:
            await asyncio.sleep(0)
            manager.emit("WARNING", "", source="demo.run", code=code)
            await asyncio.sleep(0)
        return capture.snapshot()

    async def both():
        return await asyncio.gather(run("left", "DEMO-W"), run("right", "DEMO-E"))

    left, right = asyncio.run(both())
    assert left["operation_id"] == "left" and right["operation_id"] == "right"
    assert [event["code"] for event in left["events"]] == ["DEMO-W"]
    assert [event["code"] for event in right["events"]] == ["DEMO-E"]


def test_reentrant_handler_and_explicit_thread_context_keep_order(manager):
    class Handler:
        def handle(self, event, *, profile):
            manager.emit("ERROR", "", source="demo.run", code="DEMO-E")

    manager.configure(handlers=[Handler()])
    with observe() as capture:
        worker = Thread(
            target=copy_context().run,
            args=(manager.emit, "WARNING", ""),
            kwargs={"source": "demo.run", "code": "DEMO-W"},
        )
        worker.start()
        worker.join(timeout=5)
        assert not worker.is_alive()
    assert [event["code"] for event in capture.snapshot()["events"]] == ["DEMO-W", "DEMO-E"]


def test_overflow_and_disabled_intervals_are_visible(manager):
    with observe(max_events=1) as limited:
        for _ in range(3):
            manager.emit("WARNING", "", source="demo.run", code="DEMO-W")
    manager.enabled = False
    assert limited.snapshot()["coverage"] == "partial"
    assert not limited.snapshot()["monitoring_disabled"]
    assert limited.snapshot()["overflow"] == 2
    assert len(limited.snapshot()["events"]) == 1
    with observe() as unavailable:
        manager.emit("WARNING", "", source="demo.run", code="DEMO-W")
    assert unavailable.snapshot()["coverage"] == "unavailable"
    manager.enabled = True
    with observe() as interrupted:
        manager.configure(enabled=False)
        manager.configure(enabled=True)
        manager.emit("WARNING", "", source="demo.run", code="DEMO-W")
    assert interrupted.snapshot()["coverage"] == "partial"
    assert interrupted.snapshot()["monitoring_disabled"]
    with observe() as empty:
        pass
    assert empty.snapshot()["coverage"] == "complete" and empty.snapshot()["events"] == []


def test_deferred_summaries_never_belong_to_the_flushing_scope(manager):
    manager.configure(duplicate_policy="emit_summary")
    with observe("original") as original:
        for _ in range(2):
            manager.emit("WARNING", "", source="demo.run", code="DEMO-W")
    manager.configure(
        routes=[{"when": {"code": "SMONITOR-EVENT-DUPLICATE-SUMMARY"}, "set": {"code": "DEMO-W"}}]
    )
    with observe("later") as later:
        assert manager.flush_duplicate_summaries()
    assert len(original.snapshot()["events"]) == 1
    assert later.snapshot()["events"] == []


@pytest.mark.parametrize(
    "options",
    [
        {"operation_id": ""},
        {"max_events": True},
        {"max_events": 1025},
        {"providers": "demo"},
        {"providers": ["demo.run"]},
        {"sources": [object()]},
        {"codes": None, "providers": None},
        {"codes": ["C"] * 1025},
    ],
)
def test_invalid_selection_leaves_active_scope_intact(manager, options):
    with observe() as outer:
        with (
            pytest.raises(ValueError) as error,
            sm.observe_diagnostics(**{"operation_id": "private", "providers": ["demo"], **options}),
        ):
            pytest.fail("invalid scope was entered")
        assert error.value.code == "SMONITOR-DIAGNOSTIC-OBSERVATION-INVALID"
        assert "private" not in str(error.value)
        manager.emit("ERROR", "", source="demo.run", code="DEMO-E")
    assert len(outer.snapshot()["events"]) == 1


def test_threshold_silence_sampling_and_coalescing_apply_before_observation(manager):
    manager.configure(
        level="ERROR",
        silence=["demo.silent"],
        filters=[{"when": {"code": "DEMO-E"}, "sample": 0.0}],
        warning_coalesce_window_s=60,
    )
    with observe() as capture:
        manager.emit("WARNING", "", source="demo.run", code="DEMO-W")
        manager.emit("ERROR", "", source="demo.silent", code="DEMO-W")
        manager.emit("ERROR", "", source="demo.run", code="DEMO-E")
        manager.configure(level="WARNING")
        for _ in range(2):
            manager.emit("WARNING", "", source="demo.run", code="DEMO-W")
    assert capture.snapshot()["events"] == [
        {"source": "demo.run", "code": "DEMO-W", "level": "WARNING"}
    ]
