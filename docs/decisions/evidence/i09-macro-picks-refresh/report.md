# I09 offline postprocessing references

## Macro pick binding update

The oracle ran eight postprocessing scenarios on clean commit 83f1b0a5a351287f360899f5604ead6b2cd9ece5. Each scenario made one production MCP tool call and zero other tool calls. The disk grader checked all eight unique jobs and 18 artifacts a second time without calling MCP again.

| Scenario | Task | MCP tool | Artifacts | Disk recheck |
|---|---|---|---|---|
| post01_solid_stress | Q03 | extract_field | 2 | pass |
| post02_shell_stress | Q03 | extract_field | 2 | pass |
| post03_glstat_history | Q06 | extract_database | 1 | pass |
| post04_matsum_ids | Q06 | extract_database | 1 | pass |
| post05_relative_displacement | Q07 | curve_ops | 2 | pass |
| post06_tensile_conversion | Q07 | curve_ops | 4 | pass |
| post07_piecewise_calculus | Q07 | curve_ops | 3 | pass |
| post08_energy_screen | Q12 | check_energy | 3 | pass |

The Q03 scenarios materialized fresh d3plot families from the project fixture. Each job was matched to its workspace and input hashes. The checks cover job identity, every artifact's byte count and SHA-256, and the scenario's numerical and metadata requirements.

## Source identity

The history index retains the original hashes for the previous reference at 7839b8b50921f477218a1d172d1c2895240c6ed4. The list below covers Python product changes since that reference.

- src/ls_prepost_mcp/core/script_request.py
- src/ls_prepost_mcp/macro_picks.py
- src/ls_prepost_mcp/native_macros.py
- src/ls_prepost_mcp/program_bundle.py
- src/ls_prepost_mcp/programs.py
- src/ls_prepost_mcp/script_tools.py

The capture includes 208 Python files under src, tools/l3 and tools/run_l3.py, 8 post YAML scenarios and 10 project fixtures. The separate full snapshot covers the native_regression source selection under src, tools and tests plus pyproject.toml and uv.lock. Installed dependencies and interpreter bytes are outside both sets. The full snapshot covers 751 files and has SHA-256 ccbd85ac49f747035560ffb4d0a44bc19d27639bee506740d68ab72351ebad7a. The raw source manifests before and after the CLI were byte-identical with SHA-256 65ebcc53fcd9869270ddf1519ea05b4580e0a892b6b4332ec04d3438e96db6ff. The compact relevant path and hash map has SHA-256 11216832140b472f0afd3b003f66464d0bcfe0fec807b58b3b032d3d446cdd74. Every captured product, scenario, fixture and harness source matched its Git blob after CRLF to LF normalization. Raw hashes depend on checkout line endings. The product change list compares Git blob identifiers.

Git reported a clean checkout before and after the run. The tracked HEAD patches including staged and unstaged changes were empty. The eight per-scenario records agreed on commit, source hashes, interpreter, package import root and clean status, with no Git errors. Source identities for four harness test files are recorded separately without counting test executions.

## Reproduction

Use a clean checkout of the recorded commit with compatible project dependencies. Python 3.11.15 was used here. Set PYTHONPATH to src and the checkout root, using the platform path separator. Direct the output to a fresh, disposable directory outside the checkout.

~~~sh
python -B tools/run_l3.py --agent oracle --domain post --out "$I09_NEW_OUTPUT"
~~~

Inspect all eight results and rerun the scenario checks on their saved workspaces. A successful CLI exit alone does not establish a pass. Job identifiers and raw hashes can differ on replay. The JSON records portable relative paths, LF-normalized source hashes and raw run hashes. Private capture files, including the curator script, raw results and CLI output, are retained separately.

## Limits

I09 remains partial at L1. The run used no external AI, LS-PrePost, GUI or solver. It does not verify native macro execution, pick binding or interactive selection. Four automation scenarios and full 20-task runs with Claude and Codex remain outstanding. Acceptance criteria and release status are unchanged.
