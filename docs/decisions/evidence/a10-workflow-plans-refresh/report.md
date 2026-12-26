# A10 public retrieval replay for Workflow discovery and planning

Clean Git commit 40e7816b8d396dee39346d0017aef55e34b7a1ce used the same public-only index for all four sets. The previous replay at 80e122e2d493c16aaacd56c45b2045315e03f1ee and the earlier regression remain in a10-control-recipes-refresh.

| Set | Queries | Prior hits | Baseline hits | Current hits | Changed rows vs baseline | API hits |
|---|---:|---:|---:|---:|---:|---:|
| legacy_20 | 20 | 14 | 14 | 14 | 0 | 0/4 |
| dev | 30 | 22 | 22 | 22 | 0 | 0/5 |
| holdout_24 | 24 | 15 | 15 | 15 | 0 | 0/4 |
| holdout_b | 24 | 13 | 13 | 13 | 0 | 0/4 |

Top-3 hits are compared with the prior control recipe replay and a fresh clean baseline at 9f31fe98c5ea665048ab66d199270f5cbf69f422. The prior and baseline corpora differ in docs/INSTALL.md and docs/KNOWN_ISSUES.md. Stable top-three references changed on DG20, HB14 and HB24. All first-correct ranks were unchanged between those two runs. The generated summary compares against the original cross-language replay.

The baseline source and text manifest SHA-256 is f1a7563f82e5cc074cafee91e5eaa4783dcbf72f6831cc3081fdcc659a153dbb. Its local SQLite SHA-256 is ae8f027c72e22fa4662cdadf9b8dcb23310449c8764bedeeff5b776e51331eda. Compared with the baseline, changed corpus inputs are none. Result row changes include score-only differences.

First-correct rank changes from the baseline were none. Stable top-three reference changes were none.

Rebuilt 68304 public documents from repository_documents, keyword_fields, fieldless entries and build_index. The keyword provider covered 3171/3171 keywords with 66902 field records, 66900 unique fields and 38 keywords without fields. The source and text manifest SHA-256 is f1a7563f82e5cc074cafee91e5eaa4783dcbf72f6831cc3081fdcc659a153dbb. The local SQLite SHA-256 is ae8f027c72e22fa4662cdadf9b8dcb23310449c8764bedeeff5b776e51331eda.

A10 remains partial at L1. All 98 frozen questions were previously exposed. No private source, external retrieval, native session, solver or independent holdout was used. The corpus contains no API references. This replay measures the evaluated search path only.
