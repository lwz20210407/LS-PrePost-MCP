# I09 reference refresh after PR151 I01 recovery-policy integration

I09 remains partial / L1. PR151 I01 session/window recovery-policy integration changed the previous I09 product closure, so eight real production MCP reference calls were rerun at the explicitly leased final clean source. This is a fresh offline reference capture, not autonomous AI or a native execution.

## Current and historical applicability

| Record | Actual revision | Scope | Applicability |
|---|---|---|---|
| This capture | 70aa9bc2efaca351b834bd132ca83ee1e82474e7 | Eight post references; one MCP each, zero other calls | Current L1 reference evidence |
| Previous I09 evidence | 26dc4eaff90f7409a2a01b53ffdade7920154c47 | Its own eight references and historical c53/a94/WIP validation | Historical only; hashes and revision labels preserved |

Changed captured products: src/ls_prepost_mcp/sessions.py, src/ls_prepost_mcp/windows_transport.py. Added: none. Removed: none. The current source closure is measured at the actual clean merged revision above. No old native capture or previous reference is rebound to this revision.

206 captured Python product files under src/**/*.py, tools/l3/*.py and tools/run_l3.py, plus 8 post YAML scenarios and 10 own input fixtures. The separate raw full-source snapshot guards the Root-specified src/tools/tests file closure and pyproject.toml/uv.lock; neither closure hashes installed dependencies or environment contents.

Source-before and source-after private manifests are byte-identical, SHA256 a2de7075d1d7c0d2acc72d1d0804ba25d407c02b374af7644bd67dfc36984b82. The canonical path/hash source-manifest digest is ce1ed28f1661d507ca157057081cc886126182ab6136ba2dd9b3cae256d868b7. All 224 captured raw file hashes were re-read and their LF-normalized bytes matched to actual Git blobs. The 206 product identities occur once in evidence.json; 8 scenario, 10 fixture and 4 harness-test identities are separate groups. Harness-test Git/LF identities are curation-time readbacks, not a test run. The actual full-source snapshot 95e201fb34e37eace28514db682ba3bb1847bdd271f90597013bead46a313297 (733 files) matches the Root-specified value before and after execution.

An actual empty tracked HEAD patch was saved immediately before the CLI, SHA256 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855, and preserved after it. The diff covers staged and unstaged tracked changes, excludes no path, and has untracked_included=false. Both source captures record clean Git status and the correct imported package root. This replaces neither the old record's acknowledged missing standalone patch nor its historical limitations.

| Scenario | Task | Production MCP tool | MCP / other calls | Artifacts | Independent disk grader |
|---|---|---|---|---|---|
| post01_solid_stress | Q03 | extract_field | 1 / 0 | 2 | pass |
| post02_shell_stress | Q03 | extract_field | 1 / 0 | 2 | pass |
| post03_glstat_history | Q06 | extract_database | 1 / 0 | 1 | pass |
| post04_matsum_ids | Q06 | extract_database | 1 / 0 | 1 | pass |
| post05_relative_displacement | Q07 | curve_ops | 1 / 0 | 2 | pass |
| post06_tensile_conversion | Q07 | curve_ops | 1 / 0 | 4 | pass |
| post07_piecewise_calculus | Q07 | curve_ops | 1 / 0 | 3 | pass |
| post08_energy_screen | Q12 | check_energy | 1 / 0 | 3 | pass |

All eight raw result records name the actual current revision, empty dirty state, source_matches_root=true and empty Git diagnostic errors. Their input hashes, UUID-bound job manifests and every artifact's size/SHA were rechecked. The independent complete-artifact grader was rerun during curation without another production MCP call. Q03 uses newly materialized genuine LASSO d3plot families; all generated family members and the source JSON are hashed. CSV, NPZ and JSON results remain private and are not copied into Git.

## Portable reproduction

Use the existing compatible project Python environment; the captured Python version is 3.11.15. Installed dependency contents and the interpreter executable were not hashed or published. Start in the matching clean checkout, set I09_REFRESH_SCRATCH to a new sanctioned dated scratch directory outside it, and use the provided private curator script (identity in evidence.json). All destinations below must be fresh.

~~~powershell
$env:PYTHONPATH = "$PWD/src;$PWD"
$env:PYTHONDONTWRITEBYTECODE = "1"
$Refresh = $env:I09_REFRESH_SCRATCH
$Capture = "$Refresh/capture-fresh"
$Head = "70aa9bc2efaca351b834bd132ca83ee1e82474e7"
$Lease = "<new-authorized-host-reference-lease>"
python -B "$Refresh/produce_i09_pr151_refresh.py" produce --repo . --capture "$Capture" --draft "$Refresh/draft-fresh" --head "$Head" --full-snapshot "$env:I09_AUTHORIZED_FULL_SNAPSHOT" --lease "$Lease" --workspace "$env:I09_WORKSPACE_ROOT" --retired docs/decisions/evidence/i09-nodout-rotation-refresh/evidence.json
~~~

For POSIX shells use PYTHONPATH=src:. and PYTHONDONTWRITEBYTECODE=1 with the same Python arguments. Capture stdout/stderr as oracle-cli.txt under the new capture directory. The curator requires actual before/after equality, clean recorded HEAD, all eight successful result checks, full input/artifact SHA256 and actual Git/LF identities. CLI exit zero alone is insufficient.

## Limits

This refresh runs no 230-test replay, SDK simulation, minimal environment, native LS-PrePost, GUI, solver, index operation or external AI. Earlier test and native results remain separately scoped at their own actual sources and revisions and are not added to these eight reference calls. The previous evidence and its private raw 575/c53/a94/development outputs retain their original bytes and hashes; its earlier proofs are not promoted into this current capture.

Four automation scenarios and actual full 20-task Claude and Codex runs remain outstanding. I09 acceptance, status, verification level and release are unchanged. Old pre scenarios, agents.py and result mathematics are not modified by this capture/curation. Any future change to the captured product closure requires another actual eight-reference refresh, not replacement SHA fields.

Public output contains portable relative names and hashes only. Absolute checkout/user/interpreter paths, raw dialogue, answers and transcripts stay private. The refresh scratch is retained for proof spot checks; no repository or workspace-root entry was created.
