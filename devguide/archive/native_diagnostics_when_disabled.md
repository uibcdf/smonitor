---
summary: Preserve native diagnostics when monitoring is disabled.
issue: MolI/smonitor#47
status: resolved
opened: 2026-12-28
closed: 2026-12-28
severity: high
verification: reproduced
area: [emitters, configuration]
guard: tests/test_emitters_toggle.py::test_disabled_monitor_preserves_native_warnings_and_logging
normative:
blocked_by: []
supersedes: []
---

# Preserve native diagnostics when monitoring is disabled

With an empty root logger, `configure(enabled=False)` intercepted a Python warning
and a consumer log record, then discarded both. Turning off the configured manager
had the same effect. Enabling logging without warning capture also installed an
unwanted warning hook.

Reproduced against 0.23.0 and dd33233 on Python 3.14.

## Resolution in `dd46d28`

Disabled monitoring now releases owned hooks. The guard exercises the initial
configuration and the property setter and checks both native outputs. Additional
tests switch between direct and logging bridges and preserve application-owned
replacements.
