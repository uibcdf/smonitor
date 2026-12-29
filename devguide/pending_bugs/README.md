# Pending bugs

Confirmed or reproducible defects in current SMonitor behaviour.

Every entry carries front matter and links to its issue under the
[reporting protocol](../reporting_protocol.md). A bug closes only when it names
the test that fails if the defect returns. A resolved entry moves to
[`../archive/`](../archive/) to preserve its record.

A document here is the analysis: what was measured, what was refuted, and what
the residue is. The issue carries the state. When the two disagree, the document
is right and the issue is stale — except at close, where the closing comment is
the final word.

The table below is generated from front matter by
`python devtools/devguide_index.py`. Do not edit it by hand.

<!-- generated: devguide_index -->

| entry | status | issue | summary |
| --- | --- | --- | --- |
| [`bundle_event_projections.md`](bundle_event_projections.md) | `active` | [MolI/smonitor#52](https://git.uibcdf.org/MolI/smonitor/issues/52) | Honor event-field redactions in bundle counts, rankings and recurrent incidents |
| [`detached_event_snapshots.md`](detached_event_snapshots.md) | `active` | [MolI/smonitor#54](https://git.uibcdf.org/MolI/smonitor/issues/54) | Detach diagnostic snapshots from mutable retained history |
| [`retention_copy_failures.md`](retention_copy_failures.md) | `active` | [MolI/smonitor#53](https://git.uibcdf.org/MolI/smonitor/issues/53) | Keep failed event retention from interrupting diagnostic delivery |

<!-- /generated -->
