# Q06 reader replay on D65

The frozen D65 MCP server ran 34 extract_database calls with native_check disabled.
Both profiles covered the 15 database requests. Compact also covered NCFORC master
and slave, DEFORC and SECFORC. The 172,889 rows reproduced the D56 reader CSV
hashes. Source families, native tables, engine receipts, scripts or registered
manifests were checked against the two referenced D56 records.

The five D56 versions supplied 51 verified database tables and 15 registered
tables. NCFORC master and slave were compared separately. Each series was joined
by entity and side, checked for consecutive states and compared in time order.
All 285,200 matched samples reproduced the recorded maximum errors. The 24
version-specific refusals remain refusals. No additional native or solver
execution occurred and these results do not certify a refused channel.

The first audit wrongly assumed zero timestamp differences. The D56 NODOUT
clock had a nonzero difference within its recorded relative tolerance. A second
attempt omitted the RCFORC side. Both failed attempts are retained locally.
The successful audit requires the historical maxima as well as the per-sample
time and value bounds, including both sides of each contact.
