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
| [`callable_type_lookup.md`](callable_type_lookup.md) | `active` | [MolI/smonitor#63](https://git.uibcdf.org/MolI/smonitor/issues/63) | Callable observation can invoke an unrelated object's __class__ property |

<!-- /generated -->
