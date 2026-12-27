# Q06 NODOUT rotation fields

All 54 host requests succeeded. Each of six public files contributed nine fields
covering three axes of rotation, angular velocity and angular acceleration.
All 231,147 values matched the independent fixed-width decimal reference exactly
after conversion to float64. Of these, 22,500 were nonzero.

| Public result | Frames | Nodes | Compared values | Nonzero |
| --- | ---: | ---: | ---: | ---: |
| `result.ansyshelp-ansys-com__doc-assets.4_2_Post_Plot_curve` | 121 | 1 | 1089 | 0 |
| `result.jascott4427__PILLARS-LSDyna.Bolt_B_Explicit` | 1001 | 2 | 18018 | 18000 |
| `result.pranavduraisamy__helmet-fit-bayes-opt.bo-runs.run0.drop` | 251 | 1 | 2259 | 2250 |
| `result.pranavduraisamy__helmet-fit-bayes-opt.bo-runs.run0.pendulum` | 251 | 1 | 2259 | 2250 |
| `result.zenodo__18598355.FEMU_Taylor.03_mat_CS_artificial` | 669 | 21 | 126441 | 0 |
| `result.zenodo__18598355.FEMU_Taylor.21_mat_JC_real` | 429 | 21 | 81081 | 0 |

The independent consumer decoded every complete paired translation and rotation
table, checked the printed node IDs against the first translation table and
verified the written solver-step endpoints, timestamps, source column names and
sign counts. For the 121-frame tutorial the written steps range from 1 to 14665.
Quantity and time labels are caller declarations. The coordinate basis, rotation
parameterization, angular units and deletion validity remain unknown. No
transform, alive mask, physical conversion or native comparison was applied.

The earlier feature, translation-equivalence, numeric oracle and local test
results remain under their original revisions in `local_regression_context`.
This NODOUT run covers only the rotation fields.

## Capture boundaries

The clean Git revision was `8efc07c5290709cfabffbe11b0b29e7fccf75ac0`. The 1,143-file source snapshot from
`tools.native_regression.execution_identity` had SHA256 `1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a`.
The tracked patch was empty. Git blob IDs, captured raw hashes and normalized
LF hashes identify selected product, test and oracle files. The test hashes
identify dependencies and prior regression context. They do not claim a new
run of those tests.

Before Service requests, after them and after independent readback, the source,
selected inputs, catalogs and frozen scripts had matching byte hashes, stat
records and immediate-parent listings. The public inputs were recovered in a
local Q06 subset. The selected files match their historical SHA256 and byte
counts. This subset has its own manifest, SHA256 `cabbdbd4909955660a0db8abbc00daa2e983bf01283c2395d1067faab7b8bbe3`.
Historical full-directory membership and manifest identity remain unverified.

A single host capture covered the two Q06 roles with 109 distinct job IDs,
108 successful CSV exports and one expected rejection. A separate standard-library
consumer in isolated mode reread the inputs, job manifests and CSVs, with no
product import or extra Service calls. Four native Python entry guards and the
child process launch guard recorded zero attempts. The observation applies to
that child. It provides no OS-wide process-monitoring claim.

The private receipt for both roles has SHA256 `decb217ebb1703a0ac980393253d9e9ed9d37769c8882e6e56913e973d173f6a`.
Original source rows, vendor files, private absolute paths, job files and
raw logs stay outside the repository. [Evidence and hashes](evidence.json)
record the selected metadata. Q06 remains partial at L1 for this mode.
External acceptance review and release status are unchanged.
