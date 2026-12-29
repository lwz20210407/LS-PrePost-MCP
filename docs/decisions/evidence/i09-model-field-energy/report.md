# I09 offline postprocessing references

## model, field extraction, energy and automation changes

The oracle ran eight postprocessing scenarios on clean commit ee5d35c810e1eec60c47a9795940f082dfe33741. Each scenario made one production MCP tool call and zero other tool calls. The disk grader checked all eight unique jobs and 18 artifacts a second time without calling MCP again.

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

The history index retains the original hashes for the previous reference at 426616d8770b2c9db0ccd2f9e13104891230b436. For the files measured there, use the product paths and Git identifiers in the [previous report](../i09-named-view-policy/report.md) and [its evidence](../i09-named-view-policy/evidence.json). The list below covers Python product changes since that reference.

- src/ls_prepost_mcp/automation/contact_check.py
- src/ls_prepost_mcp/automation/contact_correction.py
- src/ls_prepost_mcp/automation/recorded_recipes.py
- src/ls_prepost_mcp/automation/workflow_plans.py
- src/ls_prepost_mcp/core/validation.py
- src/ls_prepost_mcp/domain/model/blocks.py
- src/ls_prepost_mcp/domain/model/cards.py
- src/ls_prepost_mcp/domain/model/deck.py
- src/ls_prepost_mcp/domain/model/includes.py
- src/ls_prepost_mcp/domain/model/keyword_docs.py
- src/ls_prepost_mcp/domain/model/materials.py
- src/ls_prepost_mcp/domain/model/operations.py
- src/ls_prepost_mcp/domain/model/parameter_audit.py
- src/ls_prepost_mcp/domain/model/parameters.py
- src/ls_prepost_mcp/domain/model/persist.py
- src/ls_prepost_mcp/domain/model/quality.py
- src/ls_prepost_mcp/domain/model/references.py
- src/ls_prepost_mcp/domain/model/schema.py
- src/ls_prepost_mcp/domain/model/scope.py
- src/ls_prepost_mcp/domain/model/tree.py
- src/ls_prepost_mcp/domain/results/energy.py
- src/ls_prepost_mcp/domain/results/energy_readers.py
- src/ls_prepost_mcp/domain/results/export.py
- src/ls_prepost_mcp/domain/results/lasso_backend.py
- src/ls_prepost_mcp/embedded.py
- src/ls_prepost_mcp/energy_tools.py
- src/ls_prepost_mcp/field_metrics_tools.py
- src/ls_prepost_mcp/field_publication.py
- src/ls_prepost_mcp/fringe_sampling.py
- src/ls_prepost_mcp/knowledge.py
- src/ls_prepost_mcp/knowledge_api.py
- src/ls_prepost_mcp/knowledge_index.py
- src/ls_prepost_mcp/model_recipes.py
- src/ls_prepost_mcp/model_save.py
- src/ls_prepost_mcp/native/commands.py
- src/ls_prepost_mcp/native_macros.py
- src/ls_prepost_mcp/post_tools.py
- src/ls_prepost_mcp/result_selector.py
- src/ls_prepost_mcp/script_tools.py
- src/ls_prepost_mcp/service.py
- src/ls_prepost_mcp/tensor_batch_shell.py
- src/ls_prepost_mcp/tensor_batches.py
- src/ls_prepost_mcp/tensor_field.py

The capture includes 267 Python files under src, tools/l3 and tools/run_l3.py, 8 post YAML scenarios and 10 project fixtures. The separate full snapshot covers the native_regression source selection under src, tools and tests plus pyproject.toml and uv.lock. Installed dependencies and interpreter bytes are outside both sets. The full snapshot covers 1333 files and has SHA-256 ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1. The raw source manifests before and after the CLI were byte-identical with SHA-256 d0d7f8ec2d6867122cc8419ff0cbf3e3b86be96ddc8b2fd163b66de099a16733. The compact relevant path and hash map has SHA-256 c52d8da26227b446796f1a26faaa14571cd32b544f190bb1d332ebccb0a17b25. Every captured product, scenario, fixture and harness source matched its Git blob after CRLF to LF normalization. Raw hashes depend on checkout line endings. The product change list compares Git blob identifiers.

Git reported a clean checkout before and after the run. The tracked HEAD patches including staged and unstaged changes were empty. The eight per-scenario records agreed on commit, source hashes, interpreter, package import root and clean status, with no Git errors. Source identities for four harness test files are recorded separately without counting test executions.

## Reproduction

Use a clean checkout of the recorded commit with compatible project dependencies. Python 3.11.15 was used here. Set PYTHONPATH to src and the checkout root, using the platform path separator. Direct the output to a fresh, disposable directory outside the checkout.

~~~sh
python -B tools/run_l3.py --agent oracle --domain post --out "$I09_NEW_OUTPUT"
~~~

Inspect all eight results and rerun the scenario checks on their saved workspaces. A successful CLI exit alone does not establish a pass. Job identifiers and raw hashes can differ on replay. The JSON records portable relative paths, LF-normalized source hashes and raw run hashes. Private capture files, including the curator script, raw results and CLI output, are retained separately.

## Limits

I09 remains partial at L1. The run used no external AI, LS-PrePost, GUI or solver. The reference tasks check Q03, Q06, Q07 and Q12. They do not verify render_fringe, validate version-specific native commands, launch a desktop renderer, run a native layer comparison or execute the four automation scenarios. Full 20-task runs with Claude and Codex remain outstanding. Acceptance criteria and release status are unchanged.
