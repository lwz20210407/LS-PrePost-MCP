# I09 offline postprocessing references

## contact correction, eroding contact and keyword persistence changes

The oracle ran eight postprocessing scenarios on clean commit 483b224cecb285fb8b19f4525034217525ea8d8d. Each scenario made one production MCP tool call and zero other tool calls. The disk grader checked all eight unique jobs and 18 artifacts a second time without calling MCP again.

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

## Scenario coverage

The eight postprocessing scenarios, their project fixtures and the four harness test files match the preceding capture. The comparison checks all prior Git blob identifiers and LF-normalized bytes. The changed Python modules listed below are part of the source inventory. The eight cases exercise postprocessing only. The preprocessor changes require independent tests.

## Source identity

The history index retains the original hashes for the previous reference at a443cb2110d84ec6e51b8ea3cbd551f17d9368cd. For the files measured there, use the product paths and Git identifiers in the [previous report](../i09-named-view-policy/report.md) and [its evidence](../i09-named-view-policy/evidence.json). The list below covers Python product changes since that reference.

- src/ls_prepost_mcp/automation/contact_check.py
- src/ls_prepost_mcp/automation/contact_correction.py
- src/ls_prepost_mcp/automation/contact_recipes.py
- src/ls_prepost_mcp/domain/model/contacts.py
- src/ls_prepost_mcp/domain/model/persist.py

The capture includes 267 Python files under src, tools/l3 and tools/run_l3.py, 8 post YAML scenarios and 10 project fixtures. The separate full snapshot covers the native_regression source selection under src, tools and tests plus pyproject.toml and uv.lock. Installed dependencies and interpreter bytes are outside both sets. The full snapshot covers 1288 files and has SHA-256 5e714324903e379be3cff568729664268ef1763fe74b6a1135eca864edab4372. The raw source manifests before and after the CLI were byte-identical with SHA-256 fa4ef7cb24d1fcc8befbf52002bcb4fb95201bb7f4b7dbc0aaecc554c3c5770a. The compact relevant path and hash map has SHA-256 a4ad33ecc1eff3a813a4ec94952a685e9fa169182f422e7024a3c8a9b704acfe. Every captured product, scenario, fixture and harness source matched its Git blob after CRLF to LF normalization. Raw hashes depend on checkout line endings. The product change list compares Git blob identifiers.

Git reported a clean checkout before and after the run. The tracked HEAD patches including staged and unstaged changes were empty. The eight per-scenario records agreed on commit, source hashes, interpreter, package import root and clean status, with no Git errors. Source identities for four harness test files are recorded separately without counting test executions.

## Reproduction

Use a clean checkout of the recorded commit with compatible project dependencies. Python 3.11.15 was used here. Set PYTHONPATH to src and the checkout root, using the platform path separator. Direct the output to a fresh, disposable directory outside the checkout.

~~~sh
python -B tools/run_l3.py --agent oracle --domain post --out "$I09_NEW_OUTPUT"
~~~

Inspect all eight results and rerun the scenario checks on their saved workspaces. A successful CLI exit alone does not establish a pass. Job identifiers and raw hashes can differ on replay. The JSON records portable relative paths, LF-normalized source hashes and raw run hashes. Private capture files, including the curator script, raw results and CLI output, are retained separately.

## Limits

I09 remains partial at L1. The run used no external AI, LS-PrePost, GUI or solver. The reference tasks check Q03, Q06, Q07 and Q12. They do not verify render_fringe, validate version-specific native commands, launch a desktop renderer, run a native layer comparison or execute the four automation scenarios. Full 20-task runs with Claude and Codex remain outstanding. Acceptance criteria and release status are unchanged.
