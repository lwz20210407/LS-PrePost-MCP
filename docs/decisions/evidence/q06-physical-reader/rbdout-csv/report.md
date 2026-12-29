# Q06 explicit LS-PrePost RBDOUT CSV exports

The host Service replayed two registered CSV exports alongside the new NODOUT rotation capture.
The 4c01270, b946e7b, 8efc07c, 96193f8 and 82a17e5 captures remain in the history index. The 54 artifact hashes agree with the previous capture.
The host Service read both exports with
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
alive mask is available. This explicit CSV route does not accept native ASCII RBDOUT. The separate R6.1.0 reader is documented separately. This capture establishes no
native LS-PrePost agreement or exporter-version equivalence.

The prior parser-only run at `c0faaeb` remains separate. Previous synthetic
coverage of equal timestamps and compact response metadata remains historical.
The source contract keeps inline identities through 10,000 rows. Larger
sequences use `contiguous_ranges_v1` after identity validation. For offsets
from zero through count minus one, the identity is `first + offset * step`.
Numeric CSV rows remain complete. Both measured files have 126 rows.

## Capture boundaries

The clean Git revision was `a443cb2110d84ec6e51b8ea3cbd551f17d9368cd`. The 1,282-file source snapshot from
`tools.native_regression.execution_identity` had SHA256 `c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e`.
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

The private receipt for both roles has SHA256 `94bfc55dad303df78c1c1e637e154a8b1de35d503c48425c3702603ae671735e`.
Original source rows, vendor files, private absolute paths, job files and
raw logs stay outside the repository. [Evidence and hashes](evidence.json)
record the selected metadata. Q06 remains partial at L1 for this mode.
External acceptance review and release status are unchanged.
