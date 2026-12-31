# I09 offline postprocessing references

## batch field comparison, endpoint ownership and wide views

The oracle ran eight postprocessing scenarios on clean commit 76a39ca33175919c4687caa6ad59f5d7af8fdf6f. Each scenario made one production MCP tool call and zero other tool calls. The disk grader checked all eight unique jobs and 18 artifacts a second time without calling MCP again.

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

The history index retains the original hashes for the previous reference at a4f39922f9941ded1c950ecef9f7f10bb503c3af. The list below covers Python product changes since that reference.

- src/ls_prepost_mcp/entity_query.py
- src/ls_prepost_mcp/field_metrics_tools.py
- src/ls_prepost_mcp/tensor_batch_shell.py
- src/ls_prepost_mcp/tensor_batches.py
- src/ls_prepost_mcp/tensor_field.py
- src/ls_prepost_mcp/view_tools.py

The capture includes 245 Python files under src, tools/l3 and tools/run_l3.py, 8 post YAML scenarios and 10 project fixtures. The separate full snapshot covers the native_regression source selection under src, tools and tests plus pyproject.toml and uv.lock. Installed dependencies and interpreter bytes are outside both sets. The full snapshot covers 1085 files and has SHA-256 661546d1b1a26d7c31dd4fd0714c3be929608a397f340b525e379f302bf44638. The raw source manifests before and after the CLI were byte-identical with SHA-256 1a7ab2f3f3f820299f3ac7e45d0a7506e715be750c6fcd3d8251876b2307a12a. The compact relevant path and hash map has SHA-256 0c6efb0aecd5ea0790ed136672602f445bafbe2275aebbe6da909baded5244ba. Every captured product, scenario, fixture and harness source matched its Git blob after CRLF to LF normalization. Raw hashes depend on checkout line endings. The product change list compares Git blob identifiers.

Git reported a clean checkout before and after the run. The tracked HEAD patches including staged and unstaged changes were empty. The eight per-scenario records agreed on commit, source hashes, interpreter, package import root and clean status, with no Git errors. Source identities for four harness test files are recorded separately without counting test executions.

## Reproduction

Use a clean checkout of the recorded commit with compatible project dependencies. Python 3.11.15 was used here. Set PYTHONPATH to src and the checkout root, using the platform path separator. Direct the output to a fresh, disposable directory outside the checkout.

~~~sh
python -B tools/run_l3.py --agent oracle --domain post --out "$I09_NEW_OUTPUT"
~~~

Inspect all eight results and rerun the scenario checks on their saved workspaces. A successful CLI exit alone does not establish a pass. Job identifiers and raw hashes can differ on replay. The JSON records portable relative paths, LF-normalized source hashes and raw run hashes. Private capture files, including the curator script, raw results and CLI output, are retained separately.

## Limits

I09 remains partial at L1. The run used no external AI, LS-PrePost, GUI or solver. The reference tasks check Q03, Q06, Q07 and Q12. They do not verify render_fringe, validate version-specific native commands, launch a desktop renderer, run a native layer comparison or execute the four automation scenarios. Full 20-task runs with Claude and Codex remain outstanding. Acceptance criteria and release status are unchanged.
