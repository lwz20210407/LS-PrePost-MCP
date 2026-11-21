# Q06 ASCII NODOUT raw rotation fields — L1 evidence draft

The exact clean revision `26dc4eaff90f7409a2a01b53ffdade7920154c47` exported all nine literal rotation fields from six registered public NODOUT inputs. The single host capture produced 54 distinct Service jobs and compared all 231147 CSV values exactly with a freshly read independent reference. A separate standard-library consumer independently reread every input, manifest and CSV; it started no new Service jobs.

Q06 remains **partial**, verification level **L1**. This record covers `table_kind=rotation`; the nine fields are `x/y/z_rotation`, `x/y/z_angular_velocity` and `x/y/z_angular_acceleration`. Printed positive node IDs, first-translation-table column order, original complete labels and written solver steps are retained. The consumer independently checked every reported solver-step range against the source.

| Input | Frames | Printed nodes | Compared rotation values | Nonzero rotation values |
| --- | ---: | ---: | ---: | ---: |
| Ansys curve sample | 121 | 1 | 1089 | 0 |
| Bolt_B_Explicit | 1001 | 2 | 18018 | 18000 |
| drop | 251 | 1 | 2259 | 2250 |
| pendulum | 251 | 1 | 2259 | 2250 |
| Taylor CS | 669 | 21 | 126441 | 0 |
| Taylor JC | 429 | 21 | 81081 | 0 |
| Total | — | — | 231147 | 22500 |

Every source/component has independently recomputed zero, positive and negative counts in `evidence.json`. The three nonzero sources and three zero sources are observed from the newly reread sources and complete CSVs. Earlier planning statistics are only an aggregate cross-check and are not the numeric-value oracle.

The capture and consumer verified the complete 728-file source snapshot, empty tracked patch, input and catalog SHA256/stat identities, exact immediate-parent namespaces, frozen private scripts, all 54 UUIDs, every manifest hash and every complete CSV hash. Product, shared-path dependency, test and oracle identities are bound to the actual revision by Git blob ID, captured raw SHA256 and portable LF SHA256.

Native execution and CPP jobs started by this capture: **0**. The child process installed four entry rejections before its explicit rotation CLI: `Service._native`, `native_results.run_batch`, `runner.run_batch` and `BatchEngine.run`; attempted entries were **0**. This is the scope of that child Python process, without an OS-wide process-monitoring claim.

Angular units, rotation parameterization and coordinate basis remain unknown. Caller quantity/time unit labels are declarations. No coordinate, angular, norm or physical conversion is performed. Curves are raw/unmasked, deletion validity is unknown and no alive mask is available. These checks establish literal field readback, without a native NODOUT comparison or a physical-rotation interpretation.

## Separate local regression context

- Feature regression: the same handwritten test file failed all nine Service rotation cases on clean `7ea0fe1`, then all nine cases passed on the implementation bytes subsequently committed as `4d8271f`.
- Translation compatibility: two owned fixtures × nine existing translation components produced 18 complete serialized parser payloads identical to the old reader. This is parser-payload equivalence, separate from the public rotation capture.
- Post-merge related tests: 401 passed and 14 public-corpus tests skipped on bytes subsequently committed as `38aebf6`; CSV and mocked Native interface smoke tests: 192 passed. These were local tests, with no actual Native run.
- Independent-oracle regression: two selected cases failed on clean `38aebf6` for a legal finite implicit exponent; the same test bytes passed both cases after the oracle fix. The related run had 540 passed and 14 skipped, comprising the earlier 401 plus 139 numeric-oracle regressions, on bytes subsequently committed as `26dc4ea`.
- Ruff passed for the scoped changes. Internal peer review is internal review; no Q06 acceptance criterion, release or task status is promoted by this record.

The historical records and original raw capture proofs remain unchanged. This draft contains metadata, identities and counts; no original input rows, private absolute paths or vendor materials are included.
