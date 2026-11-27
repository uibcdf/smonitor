from smonitor.policy import engine as policy_engine
from smonitor.policy.engine import PolicyEngine


class DummyHandler:
    def __init__(self, name):
        self.name = name


def test_policy_rate_limit():
    engine = PolicyEngine()
    engine.set_filters([{"when": {"code": "X"}, "rate_limit": "1/2"}])
    handlers = [DummyHandler("console")]
    event = {"code": "X"}

    # First allowed
    _, hs1 = engine.apply(event, handlers)
    assert hs1

    # Second blocked
    _, hs2 = engine.apply(event, handlers)
    assert hs2 == []

    # Third allowed again
    _, hs3 = engine.apply(event, handlers)
    assert hs3


def test_rate_limit_rules_have_independent_counters():
    engine = PolicyEngine()
    handlers = [DummyHandler("console")]
    engine.set_filters(
        [
            {"when": {"source": "client.a"}, "rate_limit": "1/2"},
            {"when": {"code": "DEMO-W001"}, "rate_limit": "1/2"},
        ]
    )
    event = {"source": "client.a", "code": "DEMO-W001"}

    admitted = [bool(engine.apply(event.copy(), handlers)[1]) for _ in range(5)]

    assert admitted == [True, False, False, False, True]


def test_reconfiguring_filters_preserves_only_unchanged_rules():
    engine = PolicyEngine()
    handlers = [DummyHandler("console")]
    first = {"when": {"code": "A"}, "rate_limit": "1/2"}
    second = {"when": {"code": "B"}, "rate_limit": "1/2"}
    engine.set_filters([first, second])
    assert engine.apply({"code": "A"}, handlers)[1]
    assert engine.apply({"code": "B"}, handlers)[1]

    engine.set_filters([first.copy(), {**second, "rate_limit": "1/3"}])

    assert engine.apply({"code": "A"}, handlers)[1] == []
    assert engine.apply({"code": "B"}, handlers)[1]
    assert engine.get_filters() == [first, {**second, "rate_limit": "1/3"}]


def test_policy_rate_limit_window(monkeypatch):
    now = 100.0
    monkeypatch.setattr(policy_engine, "monotonic", lambda: now)
    engine = PolicyEngine()
    engine.set_filters([{"when": {"code": "X"}, "rate_limit": "1/2@5"}])
    handlers = [DummyHandler("console")]
    event = {"code": "X"}

    assert engine.apply(event, handlers)[1]
    now = 105.0
    assert engine.apply(event, handlers)[1] == []
    now = 111.0
    assert engine.apply(event, handlers)[1]


def test_rate_limit_prunes_idle_groups_even_if_an_earlier_rule_drops_the_event(monkeypatch):
    now = 100.0
    monkeypatch.setattr(policy_engine, "monotonic", lambda: now)
    engine = PolicyEngine()
    engine.set_filters(
        [
            {"when": {"code": "DROP"}, "drop": True},
            {"when": {"category": "timed"}, "rate_limit": "1/3@5"},
            {"when": {"category": "untimed"}, "rate_limit": "1/3"},
        ]
    )
    timed_limit = engine._filters[1][1]
    handlers = [DummyHandler("console")]
    expired = {"category": "timed", "message": "idle"}
    active = {"category": "timed", "message": "active"}
    untimed = {"category": "untimed", "message": "untimed"}
    dropped = {"code": "DROP"}

    assert engine.apply(expired, handlers)[1]
    now = 101.0
    assert engine.apply(active, handlers)[1]
    assert engine.apply(untimed, handlers)[1]
    now = 104.0
    assert engine.apply(active, handlers)[1] == []
    now = 105.0
    assert engine.apply(dropped, handlers)[1] == []
    assert set(timed_limit.counters) == {"idle", "active"}

    now = 108.0
    assert engine.apply(dropped, handlers)[1] == []
    assert set(timed_limit.counters) == set(timed_limit.deadlines) == {"active"}
    assert engine.apply(active, handlers)[1] == []
    assert engine.apply(untimed, handlers)[1] == []
    assert engine.apply(expired, handlers)[1]


def test_expiration_follows_earliest_window_across_rules(monkeypatch):
    now = 100.0
    monkeypatch.setattr(policy_engine, "monotonic", lambda: now)
    engine = PolicyEngine()
    rules = [
        {"when": {"code": "LONG"}, "rate_limit": "1/2@10"},
        {"when": {"code": "SHORT"}, "rate_limit": "1/2@2"},
    ]
    engine.set_filters(rules)
    long_limit, short_limit = (limiter for _, limiter in engine._filters)
    handlers = [DummyHandler("console")]
    assert engine.apply({"code": "LONG"}, handlers)[1]
    now = 101.0
    assert engine.apply({"code": "SHORT"}, handlers)[1]

    now = 104.0
    assert engine.apply({"code": "OTHER"}, handlers)[1]
    assert long_limit.counters and not short_limit.counters
    now = 111.0
    assert engine.apply({"code": "OTHER"}, handlers)[1]
    assert not long_limit.counters


def test_policy_tags_membership():
    engine = PolicyEngine()
    engine.set_filters([{"when": {"tags": "io"}, "rate_limit": "1/1"}])
    handlers = [DummyHandler("console")]
    event = {"tags": ["io", "selection"]}
    _, hs = engine.apply(event, handlers)
    assert hs


def test_policy_drop_and_transform():
    engine = PolicyEngine()
    engine.set_filters([{"when": {"code": "DROP"}, "drop": True}])
    engine.set_routes([{"when": {"code": "X"}, "transform": {"tags": ["critical"]}}])
    handlers = [DummyHandler("console")]

    event_drop = {"code": "DROP"}
    _, hs_drop = engine.apply(event_drop, handlers)
    assert hs_drop == []

    event_x = {"code": "X"}
    ev, hs = engine.apply(event_x, handlers)
    assert hs
    assert ev["tags"] == ["critical"]


def test_policy_rename_drop_add_tags():
    engine = PolicyEngine()
    engine.set_routes(
        [
            {
                "when": {"level": "WARNING"},
                "rename": {"source": "origin"},
                "drop_fields": ["exception_type"],
                "add_tags": ["review"],
            }
        ]
    )
    handlers = [DummyHandler("console")]
    event = {"level": "WARNING", "source": "s", "exception_type": "E", "tags": ["x"]}
    ev, _ = engine.apply(event, handlers)
    assert "origin" in ev and ev["origin"] == "s"
    assert "source" not in ev
    assert "exception_type" not in ev
    assert ev["tags"] == ["x", "review"]


def test_policy_sample_and_set_extra():
    engine = PolicyEngine()
    engine.set_filters([{"when": {"code": "X"}, "sample": 0.0}])
    handlers = [DummyHandler("console")]
    event = {"code": "X", "extra": {"a": 1}}
    _, hs = engine.apply(event, handlers)
    assert hs == []

    engine.set_filters([])
    engine.set_routes(
        [
            {
                "when": {"code": "X"},
                "set_extra": {"b": 2},
            }
        ]
    )
    ev, _ = engine.apply(event, handlers)
    assert ev["extra"]["a"] == 1
    assert ev["extra"]["b"] == 2
