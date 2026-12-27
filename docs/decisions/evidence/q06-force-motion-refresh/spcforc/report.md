# Q06 SPCFORC default reader

The default Service reader on clean commit 8efc07c5290709cfabffbe11b0b29e7fccf75ac0 reproduced all 270,192 stored
values in 9 public curves. Every CSV matched the prior artifact byte for byte.
The independent literal-token verifier checked the source against every exported value.
This is L1 host evidence. Q06 remains partial.

| Public input | Frames | Entities | Components | Values |
| --- | ---: | ---: | ---: | ---: |
| result.jascott4427__PILLARS-LSDyna.Bolt_B_Explicit | 1000 | 45 | 6 | 270,000 |
| result.node997__dyna_pladebuk.Plade_300_150_4.BB | 2 | 32 | 3 | 192 |

The reader reported 130,506 nonzero samples. The file without moments yielded three expected rejections. No missing component was filled with zero. Local directions are retained as printed.

## Reproduction and limits

Run tools/verify_ascii_spcforc_corpus.py with the registered corpus and a fresh output folder. Use --reader service, --expect-head with the recorded commit and --lease D33-Q06-host-only.

The shared default-reader run contains 69 successful and five rejected jobs.
These totals include all three default readers once. Source files, 12 registered
members, two catalogs and verification scripts matched at five checkpoints.
The restored corpus has its own catalog and directory listings. All selected
input hashes and sizes agree with the prior capture. No solver or native
application was used. Units, physical basis and deletion validity remain outside
this comparison.

The 1,143-file source snapshot has SHA-256 1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a.
The [evidence record](evidence.json) retains job identities and artifact hashes.
