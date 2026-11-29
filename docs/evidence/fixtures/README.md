# OpenBible regression fixtures

These are previously installed relationship indexes from OpenBible.info under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). They contain
relationships and metadata, without Scripture quotations. The app does not
install them. Native checks and performance workflows use them in disposable
test profiles without depending on changing upstream downloads.

| Fixture | Source | Decompressed SQLite SHA-256 |
| --- | --- | --- |
| [Cross-references](../client-feedback-20261027/fixtures/openbible-cross-references.sqlite3.gz) | [OpenBible cross-references](https://www.openbible.info/labs/cross-references/) | `9b3659752c477e1e3be89ae55562734eae55328d2299eac4b7985b8825b9e993` |
| [Topics](../topic-followups-146-147/fixtures/openbible-topics.sqlite3.gz) | [OpenBible topics](https://www.openbible.info/topics/) | `90db0daa43b1981a82d66481dc07211e395eba5ab56c15a8ee57cdb06d1ec209` |

The cross-reference index contains 344,799 directed relationships from the
audited 19 October 2026 dataset. Bible validated and indexed it on 23 October.
The original archive SHA-256 is
`5f61f4525156b7c7b8f7ae07e3a4225038cf4b60def39247df8b92916e14c56f`.
See the [cross-reference source audit](../../archive/2026-10/OPENBIBLE_REFERENCES_47.md)
for the transformation and numbering limits.

The topic index contains 6,712 topics and 71,358 relationships from the
validated 19 October 2026 dataset. Bible indexed and deduplicated exact ranges
and retained the source IDs. The original archive SHA-256 is
`47bc1cb1defe5b8f0f65ca9966cd99ff151b7f22cab18ef9c99eda6a244df7cc`.
See the [topic validation report](../../archive/2026-11/validation/evidence/topic-followups-146-147/README.md).

The SQLite metadata retains the source, archive digest, license, transformations
and row counts. The fixtures stay under `docs/evidence/` to keep them out of
the application and the compact corresponding-source archive.
