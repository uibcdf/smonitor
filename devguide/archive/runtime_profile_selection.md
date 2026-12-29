---
summary: Select the effective profile before applying its defaults.
issue: MolI/smonitor#49
status: resolved
opened: 2026-12-28
closed: 2026-12-28
severity: medium
verification: reproduced
area: [configuration, profiles]
guard: tests/test_config_precedence.py::test_runtime_profile_selects_template_block_before_level_overrides
normative:
blocked_by: []
supersedes: []
---

# Select the effective profile before applying its defaults

The packaged template selected the user block before applying a runtime request
for dev. The resulting profile was dev but its threshold was WARNING. The same
selection through the environment admitted INFO. A standalone PROFILE could also
be ignored.

Reproduced against 0.23.0 and dd33233 on Python 3.14.

## Resolution in `dd46d28`

The runtime profile participates in block selection. Environment and explicit
field overrides still apply afterward. The guard copies the packaged template,
checks actual INFO delivery and exercises level precedence. A second case checks a
standalone declaration.
