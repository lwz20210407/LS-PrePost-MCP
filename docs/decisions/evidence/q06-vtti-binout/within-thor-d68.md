# D68 THOR database checks

The [public THOR inputs](https://doi.org/10.15787/VTT1/D9UA9N) were matched
to the archived member sizes, CRCs and SHA-256 digests. The isolated reviewer
read LSDA symbol values directly, without importing the MCP service.

The full and compact routes each exported 76,030 database rows. Each also
rejected the missing beam ID 50000009 without publishing a table.
Three author-provided load curves were compared over 761 time samples each
in both profiles. The original archive, plot commands, units as stored and
rounding checks are preserved in [the curve record](external-curves-d68.json).
The [binout record](thor-d68.json) keeps all jobs and the source hashes.
No LS-PrePost or solver process was started in this replay.
