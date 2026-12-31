# I09 offline postprocessing references

## INCLUDE and transformation update

The oracle ran eight postprocessing scenarios on clean commit abcf22023311222e9d8dcf0f75d475f5fe6831ae. Each scenario made one production MCP tool call and zero other tool calls. The disk grader checked all eight unique jobs and 18 artifacts a second time without calling MCP again.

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

The history index retains the original hashes for the previous reference at 70aa9bc2efaca351b834bd132ca83ee1e82474e7. The list below covers Python product changes since that reference.

- src/ls_prepost_mcp/config.py
- src/ls_prepost_mcp/embedded.py
- src/ls_prepost_mcp/engine/batch.py
- src/ls_prepost_mcp/model_save.py
- src/ls_prepost_mcp/native/versions.py
- src/ls_prepost_mcp/native_transform.py
- src/ls_prepost_mcp/service.py
- src/ls_prepost_mcp/sessions.py

The capture includes 207 Python files under src, tools/l3 and tools/run_l3.py, 8 post YAML scenarios and 10 project fixtures. The separate full snapshot covers the native_regression source selection under src, tools and tests plus pyproject.toml and uv.lock. Installed dependencies and interpreter bytes are outside both sets. The full snapshot covers 741 files and has SHA-256 dcc4c8b6f8e1c2170039b92489b64cb3e8e3f96e56380502656da7c39b4ff2dd. The raw source manifests before and after the CLI were byte-identical with SHA-256 ae3c850fd76f6e3ebca2518b956ca17cdc7f8f47e4b1c95d8700f22ba9d483e6. The compact relevant path and hash map has SHA-256 4297f193407c8ab32591da39b31b6cbfa6f22f40ec6ff15ec5713729d1cbbbe7. Every captured product, scenario, fixture and harness source matched its Git blob after CRLF to LF normalization. Raw hashes depend on checkout line endings. The product change list compares Git blob identifiers.

Git reported a clean checkout before and after the run. The tracked HEAD patches including staged and unstaged changes were empty. The eight per-scenario records agreed on commit, source hashes, interpreter, package import root and clean status, with no Git errors. Source identities for four harness test files are recorded separately without counting test executions.

## Reproduction

Use a clean checkout of the recorded commit with compatible project dependencies. Python 3.11.15 was used here. Set PYTHONPATH to src and the checkout root, using the platform path separator. Direct the output to a fresh, disposable directory outside the checkout.

~~~sh
python -B tools/run_l3.py --agent oracle --domain post --out "$I09_NEW_OUTPUT"
~~~

Inspect all eight results and rerun the scenario checks on their saved workspaces. A successful CLI exit alone does not establish a pass. Job identifiers and raw hashes can differ on replay. The JSON records portable relative paths, LF-normalized source hashes and raw run hashes. Private capture files, including the curator script, raw results and CLI output, are retained separately.

## Limits

I09 remains partial at L1. The run used no external AI, LS-PrePost, GUI or solver. It does not verify native INCLUDE handling or save and reopen behavior. Four automation scenarios and full 20-task runs with Claude and Codex remain outstanding. Acceptance criteria and release status are unchanged.
