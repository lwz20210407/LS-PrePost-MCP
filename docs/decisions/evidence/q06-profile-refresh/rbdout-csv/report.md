# Q06 explicit LS-PrePost RBDOUT CSV exports

The host Service read two registered CSV exports with
`extract_database(database="rbdout", source_kind="lspp_csv_export")`.
All 54 positive requests succeeded. The exported CSVs matched all 6,804
reference values after decimal-token conversion to float64. The 3,024
rotational values included 1,440 nonzero values.

| Member | Rows | Stored quantities | Nonzero values | Duplicate times |
| --- | ---: | ---: | ---: | ---: |
| `zenodo__21476569/extracted/c1_v1.89_rbdout_All.csv` | 126 | 27 | 1760 | 0 |
| `zenodo__21476569/extracted/c5_2.5_rbdout_All.csv` | 126 | 27 | 1880 | 0 |

The consumer independently compared every time, stored value, header,
source-line identity and sample index. The one 146-byte native ASCII stub
failed as expected under the CSV route and produced no artifact. This brings
the total to 55 distinct host requests. Its individual SHA256, file metadata
and parent directory were checked at every checkpoint. The earlier 26dc4ea
capture retained only the aggregate historical guard for that negative case.

Printed token `90` has unknown physical mapping. IDs are null. Caller quantity
and time units do not establish the angular units or coordinate basis.
Resultants are literal stored columns. Deletion validity remains unknown and no
alive mask is available. The run establishes no native ASCII RBDOUT parser,
native LS-PrePost agreement or exporter-version equivalence.

The prior parser-only run at `c0faaeb` remains separate. Previous synthetic
coverage of equal timestamps and compact response metadata remains historical.
The source contract keeps inline identities through 10,000 rows. Larger
sequences use `contiguous_ranges_v1` after identity validation. For offsets
from zero through count minus one, the identity is `first + offset * step`.
Numeric CSV rows remain complete. Both measured files have 126 rows.

## Capture boundaries

The clean Git revision was `abcf22023311222e9d8dcf0f75d475f5fe6831ae`. The 741-file source snapshot from
`tools.native_regression.execution_identity` had SHA256 `dcc4c8b6f8e1c2170039b92489b64cb3e8e3f96e56380502656da7c39b4ff2dd`.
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

The private receipt for both roles has SHA256 `388a0cf6973a0989f58250ff5a43a658f9e18aad7c95fd0b6ee528700ea7b6a5`.
Original source rows, vendor files, private absolute paths, job files and
raw logs stay outside the repository. [Evidence and hashes](evidence.json)
record the selected metadata. Q06 remains partial at L1 for this mode.
External acceptance review and release status are unchanged.
