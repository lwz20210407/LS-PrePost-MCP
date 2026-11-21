# I09 postprocessing offline evidence

Status remains partial / L1. This report records eight deterministic offline reference scenarios, each solved by one real production MCP call. No external language model or autonomous agent was run. It does not complete the 20-task Claude/Codex acceptance.

## Current effective capture

The only current capture is at 5754457d6b974dd73af07118216163e30d694ade. All eight raw result provenance records name that actual revision, empty dirty state, source_matches_root=true and empty Git diagnostic errors. The Python runtime reported by the original results is 3.11.15; the executable path and local user directories are withheld.

All captured src/**/*.py, tools/l3/*.py and tools/run_l3.py (205 Python files), plus 8 post YAML scenarios and 10 own input fixtures. No claim over the full repository, non-Python registry data, lockfiles, installed dependencies or environment contents.

The 223 relevant source/input entries were captured before and after the run, with byte-identical private manifests: ef66e1c9d71cd32ce419e585a565c44d10bfcf78f2b1117b8389244890150f3e. The normalized path-to-raw-hash source manifest digest is d7596c97c10de8d3b83af8b10d7fbcf01956f83d68b8384d31c57025ce8fd142. Every captured raw file was re-read without mutation, LF-normalized, and compared to the actual Git blob for the recorded revision. The product source identities occur once in evidence.json: 205 Python files. The 8 scenario, 10 input-fixture and 4 test-source identities are separate groups.

The Git diff SHA256 is e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855, for the documented full tracked HEAD diff command with no excluded paths and untracked_included=false. This empty patch was independently read during curation from the same unchanged clean head. The original execution before/after manifests recorded empty git status but did not save a standalone patch; no missing historical patch is fabricated. Test-source Git/LF identities are curation-time readbacks, not a claim that every earlier pytest source tree was frozen.

| Current scenario | Task | Production MCP tool | MCP / other calls | Full artifact grader | 当前有效 / 已被取代 |
|---|---|---|---|---|---|
| post01_solid_stress | Q03 | extract_field | 1 / 0 | pass | 当前：记录来源范围内的 L1 参考 |
| post02_shell_stress | Q03 | extract_field | 1 / 0 | pass | 当前：记录来源范围内的 L1 参考 |
| post03_glstat_history | Q06 | extract_database | 1 / 0 | pass | 当前：记录来源范围内的 L1 参考 |
| post04_matsum_ids | Q06 | extract_database | 1 / 0 | pass | 当前：记录来源范围内的 L1 参考 |
| post05_relative_displacement | Q07 | curve_ops | 1 / 0 | pass | 当前：记录来源范围内的 L1 参考 |
| post06_tensile_conversion | Q07 | curve_ops | 1 / 0 | pass | 当前：记录来源范围内的 L1 参考 |
| post07_piecewise_calculus | Q07 | curve_ops | 1 / 0 | pass | 当前：记录来源范围内的 L1 参考 |
| post08_energy_screen | Q12 | check_energy | 1 / 0 | pass | 当前：记录来源范围内的 L1 参考 |

The stress inputs are genuine LASSO-written/readable d3plot families produced from the committed own JSON specification. The source JSON and all actual binary family members are hashed. State 2 is non-final, every state has distinct nonzero tensors, deletion flags differ, and the shell uses an explicit single stored point. Q06 uses only small own ASCII files; Q07 uses own CSV histories; Q12 checks all nullable CSV cells and the JSON summary. Materialized binaries and result artifacts remain private; they are not copied into Git.

The grader selects the newest target-operation job before validating requested parameters. It then verifies the normalized JobResult verdict, UUID, fixture paths and full SHA256s, source family namespace, link confinement, artifact size/SHA, and all rows/components/IDs/times/validity/units and required metadata. Answers, previews and producer checksums alone cannot pass. Required failed/invalid or missing evidence now follows the normalized contract verdict rather than the raw succeeded claim.

## Current versus historical evidence

| Historical run | Passing scenarios | Actual revision from each raw provenance | State | 当前有效 / 已被取代 |
|---|---|---|---|---|
| oracle-first | 5/8 | a263eeb795facb15dda6afbc19fa3183fba11a7e | dirty WIP | historical |
| oracle-second | 5/8 | a263eeb795facb15dda6afbc19fa3183fba11a7e | dirty WIP | historical |
| oracle-third | 8/8 | a263eeb795facb15dda6afbc19fa3183fba11a7e | dirty WIP | historical |
| oracle-clean | 8/8 | c53b11d59a3af8e587f125106c552d05d46812cd | clean | historical |
| oracle-final | 8/8 | a94ccef7231892638f56ee6798ee0b0ef423a673 | clean | historical |

The first/second/third development runs are explicitly partial WIP evidence, even where all eight references passed. Their recorded revisions remain the base revision with dirty edits; they are not attributed to later commits. The clean c53 and a94 runs are retained unchanged as historical captures. The clean a94 run predates the required-check consumer fix and is not the current validated grader evidence.

| Validation | Recorded result | Execution binding | 当前有效 / 已被取代 |
|---|---|---|---|
| Real run.error regression baseline | 1 failed as expected | a263 exact base named in the command transcript; old runner has no embedded provenance | Historical defect reproduction |
| Same external run.error regression after fix | 1 passed | c53 clean, from raw result provenance | Historical bug confirmation |
| Related harness intermediate run | 217 passed / 8 skipped | a263 dirty WIP; representative runtime provenance only | Development validation |
| Related pre/post/runtime limited run | 230 passed / 8 skipped | a263 dirty WIP; not a full-repository suite or clean c53 run | Development validation |
| Optional-SDK import-denial run | 144 passed / 53 skipped | a263 dirty WIP; imports denied in the shared interpreter | Scoped SDK-free behavior, not full minimal-environment CI |
| Git timeout/runtime followup | 4 passed / 195 deselected | c53 dirty WIP, from raw representative provenance | Small diagnostic validation |
| Required-check baseline | 3 failed as expected | a94 clean; identical private before/after captures | Historical peer-found defect reproduction |
| Required-check plus runtime followup | 7 passed / 195 deselected | a94 dirty WIP, from representative provenance | Same test bytes and final contract fix |
| Final reference CLI | 8/8, one MCP per scenario | 5754457d6b974dd73af07118216163e30d694ade clean, all eight own provenance records | Current L1 reference evidence |

These counts overlap and must not be added. Eight oracle calls are eight reference replays, not eight autonomous-agent completions. The 230 limited tests had 8 unprivileged-symbolic-link permission skips; all 8 hardlink rejection controls actually ran. The import-denial run had 47 optional binary positive/related-case skips plus 6 symbolic-link permission skips. Its six ASCII/CSV real reference cases, no-job checks and run-error checks continued; there was no new module-wide optional SDK skip.

The real run.error regression uses the identical external and committed test SHA256 c2d1f47c0544eb4987bbf8a06a280a7269b1ec22d573c3956dc81a33c0c349f2. The three failed/missing/invalid required-check controls use identical external and committed test SHA256 9c5434cc55a470ae3cb226f2164b09ca57467c973cfc547260649163905f4d52. They execute real Q06 production calls, leave input and numeric artifacts unchanged, and add only required evidence to a raw succeeded JobResult. Scoped Ruff and diff-whitespace checks passed during implementation/followups; no new full suite was run for curation.

## Portable reproduction

Use an existing project-compatible Python environment with the project's regular dependencies; LASSO is needed only for the two positive binary references and related tests. The historical import-denial probe is not an environment installation or dependency lock. It uses a private MetaPathFinder that rejects top-level lasso and ansys imports; its source hash is in the manifest. No installed dependency contents were hashed.

Start in the matching repository checkout. Set I09_SCRATCH to a new dated scratch directory outside the checkout, under the user's sanctioned workspace temp directory. All output destinations below are fresh names. The original absolute checkout, interpreter and user paths are intentionally omitted.

PowerShell environment and commands:

~~~powershell
$env:PYTHONPATH = "$PWD/src;$PWD"
$env:PYTHONDONTWRITEBYTECODE = "1"
$Scratch = $env:I09_SCRATCH
python -B tools/run_l3.py --agent oracle --domain post --out "$Scratch/oracle-current-fresh"
python -B -m pytest tests/test_l3_harness.py tests/test_l3_post_harness.py tests/test_l3_post_runtime.py -q -p no:cacheprovider --basetemp="$Scratch/related-tests-fresh"
python -B -m pytest tests/test_l3_post_runtime.py tests/test_l3_post_harness.py tests/test_l3_post_contract.py -k "raw_success_with_required or real_mcp_error or successful_runtime or git_provenance" -q -p no:cacheprovider --basetemp="$Scratch/contract-runtime-fresh"
python -B -m pytest tests/test_l3_post_contract.py -q -p no:cacheprovider --basetemp="$Scratch/required-check-fresh"
ruff check tools/l3 tools/run_l3.py tests/test_l3_post_harness.py tests/test_l3_post_runtime.py tests/test_l3_post_contract.py --no-cache
Copy-Item tests/test_l3_post_runtime.py "$Scratch/baseline_runtime_test.py"
Copy-Item tests/test_l3_post_contract.py "$Scratch/contract_required_regression.py"
python -B -m pytest "$Scratch/baseline_runtime_test.py" -q -p no:cacheprovider --basetemp="$Scratch/run-error-green-fresh"
python -B -m pytest "$Scratch/contract_required_regression.py" -q -p no:cacheprovider --basetemp="$Scratch/required-check-green-fresh"
python -B "$Scratch/sdk_free_runner.py" tests/test_l3_post_harness.py tests/test_l3_post_runtime.py -q -p no:cacheprovider --basetemp="$Scratch/sdk-import-denial-fresh"
~~~

The SDK import-denial command above uses this small helper saved only under scratch; the original private helper's exact hash is retained in evidence.json. It changes no installed package:

~~~python
import importlib.abc
import sys

class NoOptionalSDK(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in {"lasso", "ansys"}:
            raise ModuleNotFoundError("optional SDK deliberately unavailable: " + fullname, name=fullname)
        return None

sys.meta_path.insert(0, NoOptionalSDK())
import pytest
raise SystemExit(pytest.main(sys.argv[1:]))
~~~

For red replay, set I09_BASELINE_CHECKOUT to an already isolated checkout of the stated baseline and verify its actual Git HEAD first. The copied external test remains outside it:

~~~powershell
$OldCheckout = $env:I09_BASELINE_CHECKOUT
git -C "$OldCheckout" rev-parse HEAD
git -C "$OldCheckout" status --porcelain
$env:PYTHONPATH = "$OldCheckout/src;$OldCheckout"
# Exact a263 baseline: expected one failure.
python -B -m pytest "$Scratch/baseline_runtime_test.py" -q -p no:cacheprovider --basetemp="$Scratch/run-error-red-fresh"
# Exact a94 baseline: expected three failures; use a separate matching old checkout.
python -B -m pytest "$Scratch/contract_required_regression.py" -q -p no:cacheprovider --basetemp="$Scratch/required-check-red-fresh"
$env:PYTHONPATH = "$PWD/src;$PWD"
~~~

For a POSIX shell, set PYTHONPATH=src:. and PYTHONDONTWRITEBYTECODE=1, then use the same Python arguments with a fresh external scratch directory. A replay on the current checkout may collect additional tests added after the historical WIP logs; it must be recorded as a new run rather than assigned the old counts.

To reproduce the historical red controls, copy the committed single regression test to scratch and run it against an isolated checkout of the named old revision with PYTHONPATH bound to that old checkout's src and root. Use separate fresh basetemps. Run the unchanged copied test against the fixed checkout for green. The two regression test hashes above must match byte-for-byte. The run.error baseline is a263eeb795facb15dda6afbc19fa3183fba11a7e; the required-check baseline is a94ccef7231892638f56ee6798ee0b0ef423a673. The import-denial recipe similarly uses its private helper with only the two original post/runtime modules and a fresh SDK-free-probe basetemp; it is not a full minimal-dependency run.

For source before/after verification, enumerate all src/**/*.py, tools/l3/*.py, tools/run_l3.py, the eight post YAMLs and the unique ten declared source fixtures; record actual HEAD, unfiltered git status and full SHA256 map before and after the CLI. Compare both maps and status, read the actual revision's Git blobs using bounded Git commands, and require raw CRLF-to-LF normalization to equal those blobs. Hash the POSIX-keyed map using the exact canonical JSON recipe in evidence.json. The private capture helper and both original manifests have retained proof hashes.

## Limits and invariants

I09 remains partial/L1 with its original acceptance and release unchanged. The 8 old pre scenario files, agents.py, all production src Python files, tasks.yaml and pyproject.toml are unchanged from the base by Git blob comparison. No production mathematics were rewritten.

Four automation scenarios remain unimplemented, and the actual complete 20-task Claude and Codex runs remain outstanding. No native LS-PrePost, GUI, solver, external AI, network download, universal corpus, installed dependency or full-environment acceptance is claimed. Future changes to any captured product source require a fresh real eight-scenario reference capture; changing only recorded SHA fields cannot renew old evidence.

All raw local result JSONs, reports, test logs, before/after captures, own binary families and generated artifacts remain private and unchanged. The public JSON contains only portable relative names and proof hashes, not absolute roots, executable paths, transcripts or answer text. The task scratch is retained for peer review and later spot checks; no workspace root entry was added.
