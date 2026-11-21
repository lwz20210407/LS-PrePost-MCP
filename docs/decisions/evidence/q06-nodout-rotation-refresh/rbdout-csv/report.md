# Q06 RBDOUT CSV export: explicit public route (L1 / partial)

| Run | Actual source | Coverage | Applicability |
|---|---|---|---|
| nodout-wrapper-26dc-rbd55-r1 | `26dc4eaff90f7409a2a01b53ffdade7920154c47`; clean; full snapshot `d149dff23f41c7f58b2c5dd4279b97bde4cbb2e5d0730d4d8f2646f1c83ceedb` / 728 files | 2 registered CSV exports; 54 successful host requests; 6804 literal-token float64 values exact, 3640 nonzero; separate failed stub request | Current captured route; selected product/test identities must still match at integration |
| parser-c0faaeb | `c0faaeb7ad0b4ef574c6c2945513a9f633a2737f` | 54 parser reads / 6804 values | Historical parser-only evidence; not public Service or Native coverage |

`extract_database(..., source_kind="lspp_csv_export", database="rbdout")` admits
this explicit CSV layout independently of filename. It is a pre-existing
LS-PrePost-format CSV export, **not native ASCII RBDOUT or binout**. The original
exporter version is not certified by this run. No LS-PrePost process was launched.

The two registered members are `c1_v1.89_rbdout_All.csv` and
`c5_2.5_rbdout_All.csv`, each with 126 rows and 27 stored quantity columns.
All 54 CSV artifacts were compared in full against the independent
CSV/Decimal-token reference. Rotational quantities account for 3024 compared
values, 1440 nonzero. Stored resultants are read literally, never recomputed.
The real sources have **zero repeated times**; equal-time row preservation is
covered separately by handwritten unit/protocol fixtures, not claimed here.

Printed export token `90` remains `mapping_unknown`, not a node/group/part/PID.
IDs are null. Quantity/time units are caller declarations; angular units and
coordinate basis remain unknown. Output is raw/unmasked with unknown deletion
validity. Unsupported entity selection and native_check reject before job/input
access. CSV numbers are not converted, interpolated, deduplicated or backfilled.

The public response retains inline sample/physical-line identity arrays up to
10,000 rows. Larger exports first validate every actual identity and use
`contiguous_ranges_v1`: count plus first/last/step for each sequence; recover
`first + offset * step` for offsets 0..count-1. All numeric CSV rows remain.
This larger-response boundary is tested using at most four synthetic rows and
a small threshold, not by allocating a large fixture in this capture.

The registered 146-byte native ASCII RBDOUT stub produces one actual failed host
request with no artifacts. This negative is separate from the 54 positives;
**native ASCII RBDOUT remains unsupported**. Total observed host UUIDs: 55.

Source SHA/stat/exact-parent namespace, catalog, 728-file code snapshot and
frozen runner checks passed before/after. A separate read-only consumer audit
rehashed all 55 manifests and 54 artifacts and recompared every output value.
Both positive source stat/namespace records were independently rechecked. The
negative stub's original stat/namespace check is recorded only by the producer's
aggregate final guard; its current bytes and audit-time stat/namespace stability
were rechecked without inventing a historical per-input record.
Four Python native-entry tripwires recorded zero attempts; this is not an
OS-wide process-monitor claim. Actual empty working-tree.patch and raw logs
remain private. Private capture receipt SHA256: `0dd3a2705571a61a1a1fbfeb53914efc25753e410424936a7d0b2c0b7f0689d4`.

Historical test observations remain tied to their actual heads: 14f3 route
combination 886 passed / 2 symlink skips; 31ca bounded-verifier 37 passed; d94fa
route/parser/verifier 595 passed; merged de184cf combination 794 passed.
Scoped old-code probes preserve 1 missing-route failure, 6 bounded-resource
failures and 9 response-identity failures; they are not relabeled native runs.

Limitations: only two registered layouts/members and their 27 stored columns;
no certified physical token mapping, native RBDOUT parser, Native comparison,
exporter-version equivalence, alive mask, coordinate conversion, mechanical
invariants or full binout-library certification. This CSV mode is **L1** and Q06
stays **partial**; existing other-mode evidence levels are not changed.

Machine-readable identities, hashes, run records and counts: [evidence.json](evidence.json).
