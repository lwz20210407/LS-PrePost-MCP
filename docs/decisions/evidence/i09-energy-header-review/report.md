# I09 offline postprocessing references

## energy reader, shell fringe and material validation changes

The oracle ran eight postprocessing scenarios on clean commit ba182e30b012c56ef535c30b470acdff5d34b6f4. Each scenario made one production MCP tool call and zero other tool calls. The disk grader checked all eight unique jobs and 18 artifacts a second time without calling MCP again.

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

## Corrections to earlier report links

Seven archived reports link to the named-view report instead of their immediate predecessor. The recorded file hashes and evidence links in the JSON history remain unchanged. The table lists the predecessor recorded by each file's historical_evidence entry.

| Archived report | Preceding report | Preceding record |
|---|---|---|
| [i09-field-contact-recovery](../i09-field-contact-recovery/report.md) | [i09-model-audit-mesh](../i09-model-audit-mesh/report.md) | [Evidence](../i09-model-audit-mesh/evidence.json) |
| [i09-mesh-quality-coverage](../i09-mesh-quality-coverage/report.md) | [i09-field-contact-recovery](../i09-field-contact-recovery/report.md) | [Evidence](../i09-field-contact-recovery/evidence.json) |
| [i09-contact-persistence](../i09-contact-persistence/report.md) | [i09-mesh-quality-coverage](../i09-mesh-quality-coverage/report.md) | [Evidence](../i09-mesh-quality-coverage/evidence.json) |
| [i09-contact-discovery](../i09-contact-discovery/report.md) | [i09-contact-persistence](../i09-contact-persistence/report.md) | [Evidence](../i09-contact-persistence/evidence.json) |
| [i09-model-field-energy](../i09-model-field-energy/report.md) | [i09-contact-discovery](../i09-contact-discovery/report.md) | [Evidence](../i09-contact-discovery/evidence.json) |
| [i09-node-selector-suffix](../i09-node-selector-suffix/report.md) | [i09-model-field-energy](../i09-model-field-energy/report.md) | [Evidence](../i09-model-field-energy/evidence.json) |
| [i09-set-boundary-routing](../i09-set-boundary-routing/report.md) | [i09-node-selector-suffix](../i09-node-selector-suffix/report.md) | [Evidence](../i09-node-selector-suffix/evidence.json) |

## Source identity

The history index retains the original hashes for the previous reference at f9d7019b7f204133bee35fd7683dcc03ef550d41. For the files measured there, use the product paths and Git identifiers in the [previous report](../i09-set-boundary-routing/report.md) and [its evidence](../i09-set-boundary-routing/evidence.json). The list below covers Python product changes since that reference.

- src/ls_prepost_mcp/domain/results/energy.py
- src/ls_prepost_mcp/domain/results/energy_readers.py
- src/ls_prepost_mcp/energy_tools.py
- src/ls_prepost_mcp/fringe_presentation.py
- src/ls_prepost_mcp/fringe_render.py
- src/ls_prepost_mcp/fringe_shell.py
- src/ls_prepost_mcp/fringe_tools.py
- src/ls_prepost_mcp/model_recipes.py
- src/ls_prepost_mcp/model_target_tools.py

The capture includes 267 Python files under src, tools/l3 and tools/run_l3.py, 8 post YAML scenarios and 10 project fixtures. The separate full snapshot covers the native_regression source selection under src, tools and tests plus pyproject.toml and uv.lock. Installed dependencies and interpreter bytes are outside both sets. The full snapshot covers 1362 files and has SHA-256 ca2a1cb4751a29c6a445f87741d628ccd6113d9221e9f440872cb59fdddec40a. The raw source manifests before and after the CLI were byte-identical with SHA-256 66d55571e3f13cf43cc97d2601516da1b644cc8e8c74ea78adb664367b8a1eb5. The compact relevant path and hash map has SHA-256 38b79f7ac83c692e45f35977481e78cd5498bcf01bf6e57fb4815a5dddbbc00d. Every captured product, scenario, fixture and harness source matched its Git blob after CRLF to LF normalization. Raw hashes depend on checkout line endings. The product change list compares Git blob identifiers.

Git reported a clean checkout before and after the run. The tracked HEAD patches including staged and unstaged changes were empty. The eight per-scenario records agreed on commit, source hashes, interpreter, package import root and clean status, with no Git errors. Source identities for four harness test files are recorded separately without counting test executions.

## Reproduction

Use a clean checkout of the recorded commit with compatible project dependencies. Python 3.11.15 was used here. Set PYTHONPATH to src and the checkout root, using the platform path separator. Direct the output to a fresh, disposable directory outside the checkout.

~~~sh
python -B tools/run_l3.py --agent oracle --domain post --out "$I09_NEW_OUTPUT"
~~~

Inspect all eight results and rerun the scenario checks on their saved workspaces. A successful CLI exit alone does not establish a pass. Job identifiers and raw hashes can differ on replay. The JSON records portable relative paths, LF-normalized source hashes and raw run hashes. Private capture files, including the curator script, raw results and CLI output, are retained separately.

## Limits

I09 remains partial at L1. The run used no external AI, LS-PrePost, GUI or solver. The reference tasks check Q03, Q06, Q07 and Q12. They do not verify render_fringe, validate version-specific native commands, launch a desktop renderer, run a native layer comparison or execute the four automation scenarios. Full 20-task runs with Claude and Codex remain outstanding. Acceptance criteria and release status are unchanged.
