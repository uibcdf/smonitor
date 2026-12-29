# Pending proposals

Work that is not yet part of the contract: a design question, a capability
argued for, a decision recorded but not implemented.

Every entry carries front matter and links to its issue under the
[reporting protocol](../reporting_protocol.md). A proposal closes as `resolved`,
`withdrawn` or `superseded`, and a resolved one names in `normative` the document
that absorbed its durable rules — a decision that leaves no rule anywhere has not landed.

`status: partial` is the honest state for a proposal that has been decided and
not yet implemented, and it is used here rather than described in prose.

The table below is generated from front matter by
`python devtools/devguide_index.py`. Do not edit it by hand.

<!-- generated: devguide_index -->

| entry | status | issue | summary |
| --- | --- | --- | --- |
| [`filtered_event_cost.md`](filtered_event_cost.md) | `active` | [MolI/smonitor#55](https://git.uibcdf.org/MolI/smonitor/issues/55) | Reduce work for filtered diagnostics while preserving emit previews |
| [`sentinel_attempt_evidence.md`](sentinel_attempt_evidence.md) | `active` | [MolI/smonitor#56](https://git.uibcdf.org/MolI/smonitor/issues/56) | Compare failure guidance and retry evidence for two selected attempts in Sentinel |

<!-- /generated -->
