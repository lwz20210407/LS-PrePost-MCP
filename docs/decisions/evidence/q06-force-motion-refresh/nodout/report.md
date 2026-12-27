# Q06 NODOUT default reader

The default Service reader on clean commit 8efc07c5290709cfabffbe11b0b29e7fccf75ac0 reproduced all 231,147 stored
values in 54 public curves. Every CSV matched the prior artifact byte for byte.
The independent literal-token verifier checked the source against every exported value.
This is L1 host evidence. Q06 remains partial.

| Public input | Frames | Entities | Components | Values |
| --- | ---: | ---: | ---: | ---: |
| result.ansyshelp-ansys-com__doc-assets.4_2_Post_Plot_curve | 121 | 1 | 9 | 1,089 |
| result.jascott4427__PILLARS-LSDyna.Bolt_B_Explicit | 1001 | 2 | 9 | 18,018 |
| result.pranavduraisamy__helmet-fit-bayes-opt.bo-runs.run0.drop | 251 | 1 | 9 | 2,259 |
| result.pranavduraisamy__helmet-fit-bayes-opt.bo-runs.run0.pendulum | 251 | 1 | 9 | 2,259 |
| result.zenodo__18598355.FEMU_Taylor.03_mat_CS_artificial | 669 | 21 | 9 | 126,441 |
| result.zenodo__18598355.FEMU_Taylor.21_mat_JC_real | 429 | 21 | 9 | 81,081 |

Only translations, velocities and accelerations are included. One input had no tables and another had a float64 underflow. Both returned a typed failure and no CSV. Rotation has a separate record.

## Reproduction and limits

Run tools/verify_ascii_nodout_corpus.py with the registered corpus and a fresh output folder. Also run tests/test_ascii_nodout_corpus.py with -k explicit_no_data and LSPP_CORPUS_DIR pointing to that corpus.

The shared default-reader run contains 69 successful and five rejected jobs.
These totals include all three default readers once. Source files, 12 registered
members, two catalogs and verification scripts matched at five checkpoints.
The restored corpus has its own catalog and directory listings. All selected
input hashes and sizes agree with the prior capture. No solver or native
application was used. Units, physical basis and deletion validity remain outside
this comparison.

The 1,143-file source snapshot has SHA-256 1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a.
The [evidence record](evidence.json) retains job identities and artifact hashes.
