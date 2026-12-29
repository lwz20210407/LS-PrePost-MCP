# D68 replay of the two recorded SPCFORC profiles

The isolated D55 auditor rechecked the original archive and all 34 measured
native curves. Its complete output matched the archived audit object. The
D68 Service then read the same 26 ASCII requests with native_check disabled
and a process launch guard. Each current reader table was paired with the
original native job receipts in the D68 comparison routine. No native job or
solver was started. [The host record](host-d68.json) keeps both job identities.

All 18 positive cases reproduced their reader CSV hashes and comparison
details across 4,076 time/value pairs. The public source accounted for 4,004
pairs and retained the recorded nonzero native rounding differences.
The other 72 pairs were from the controlled cases. Four absent-moment requests
failed before any comparison. A further four requests produced valid host
tables and then failed comparison against deliberately wrong native component
or node selections. Those four mismatches remain recorded failures.
