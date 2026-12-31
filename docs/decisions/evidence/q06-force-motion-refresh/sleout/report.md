# Q06 SLEOUT default reader

The default Service reader on clean commit 8efc07c5290709cfabffbe11b0b29e7fccf75ac0 reproduced all 14,490 stored
values in 6 public curves. Every CSV matched the prior artifact byte for byte.
The independent literal-token verifier checked the source against every exported value.
This is L1 host evidence. Q06 remains partial.

| Public input | Frames | Entities | Components | Values |
| --- | ---: | ---: | ---: | ---: |
| result.jascott4427__PILLARS-LSDyna.Bolt_B_Explicit | 1001 | 3 | 3 | 9,009 |
| result.praveenvenky110395__LS-DYNA-Crimping-Simulation.results | 261 | 7 | 3 | 5,481 |

The two side energies and frictional energy are stored values. The comparison covers 6,757 nonzero samples.

## Reproduction and limits

Run tools/verify_ascii_sleout_corpus.py with the registered corpus and a fresh output folder.

The shared default-reader run contains 69 successful and five rejected jobs.
These totals include all three default readers once. Source files, 12 registered
members, two catalogs and verification scripts matched at five checkpoints.
The restored corpus has its own catalog and directory listings. All selected
input hashes and sizes agree with the prior capture. No solver or native
application was used. Units, physical basis and deletion validity remain outside
this comparison.

The 1,143-file source snapshot has SHA-256 1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a.
The [evidence record](evidence.json) retains job identities and artifact hashes.
