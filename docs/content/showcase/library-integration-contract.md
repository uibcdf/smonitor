# Library Integration Contract

This showcase targets developers integrating SMonitor into a host library.

## Problem

You want consistent diagnostics across your package without scattering custom
hardcoded monitoring logic across modules.

## Pattern

Define configuration in `mylib/_smonitor.py`, define contracts in
`mylib/_private/smonitor/`, and instrument API boundaries with `@signal`.

```python
# mylib/_smonitor.py
CONFIG = {
    "profile": "user",
    "theme": "rich",
    "strict_signals": True,
    "strict_schema": True,
}
```

```python
# mylib/_private/smonitor/catalog.py
CODES = {
    "MYLIB-W001": {
        "level": "WARNING",
        "message": "Selection is ambiguous.",
        "hint": "Use a more specific selector.",
    }
}

SIGNALS = {
    "mylib.select": {"codes": ["MYLIB-W001"]},
}
```

```python
# A/select.py
import smonitor

@smonitor.signal
def select(items, query):
    if query == "all":
        smonitor.emit(
            "WARNING",
            "Selection is ambiguous.",
            code="MYLIB-W001",
            source="mylib.select",
        )
```

## Why this works

- contract and behavior stay centralized;
- diagnostics are stable for users, QA, and automation;
- each emitted event carries reusable metadata.

## Where to apply

- public API entrypoints;
- data conversion boundaries;
- optional backend selection paths.

## Collective unit validation

The collective test passes `1 picosecond` to an API that expects a length.
PyUnitWizard provides the quantity and ArgDigest rejects it with
`DigestValueError`. SMonitor's user console identifies the `distance` argument,
shows the expected length dimension `[L]`, and renders the provider's hint.
DepDigest supplies Pint installation guidance for environments that need it.

The JSON handler records `ARG-ERR-VAL-001` with the attempt's correlation ID.
Supplying `1 nanometer` succeeds and produces no new event with that code.
The identity bundle carries the failure's code and fingerprint and excludes
the synthetic marker attached to the original event.

Run the test in the development environment with the sibling ArgDigest,
DepDigest, and PyUnitWizard checkouts alongside SMonitor.

```bash
SMONITOR_REQUIRE_COLLECTIVE_E2E=1 pytest --receptor=llm tests/e2e/test_collective_error_path.py
```
