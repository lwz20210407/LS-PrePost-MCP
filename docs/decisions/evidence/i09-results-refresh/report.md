# I09 offline postprocessing references

## result extraction, native path isolation and workflow update

The oracle ran eight postprocessing scenarios on clean commit 96193f8e751803798e18cda395880a4608af084b. Each scenario made one production MCP tool call and zero other tool calls. The disk grader checked all eight unique jobs and 18 artifacts a second time without calling MCP again.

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

The history index retains the original hashes for the previous reference at 82a17e5e5614b0d562a32cee0574d9772ae04c2a. The list below covers Python product changes since that reference.

- src/ls_prepost_mcp/automation/contact_check.py
- src/ls_prepost_mcp/automation/keyword_check.py
- src/ls_prepost_mcp/automation/model_audit.py
- src/ls_prepost_mcp/automation/recipes.py
- src/ls_prepost_mcp/automation/recorded_recipes.py
- src/ls_prepost_mcp/core/native_log.py
- src/ls_prepost_mcp/core/script_request.py
- src/ls_prepost_mcp/energy_tools.py
- src/ls_prepost_mcp/engine/environment.py
- src/ls_prepost_mcp/entity_query.py
- src/ls_prepost_mcp/fringe_diagnostics.py
- src/ls_prepost_mcp/fringe_image.py
- src/ls_prepost_mcp/fringe_node_precision.py
- src/ls_prepost_mcp/fringe_nodes.py
- src/ls_prepost_mcp/fringe_presentation.py
- src/ls_prepost_mcp/fringe_render.py
- src/ls_prepost_mcp/fringe_thickness.py
- src/ls_prepost_mcp/fringe_tools.py
- src/ls_prepost_mcp/fringe_validation.py
- src/ls_prepost_mcp/fringe_window_image.py
- src/ls_prepost_mcp/fringe_window_title.py
- src/ls_prepost_mcp/gui_fringe.py
- src/ls_prepost_mcp/gui_quality.py
- src/ls_prepost_mcp/history_tools.py
- src/ls_prepost_mcp/knowledge.py
- src/ls_prepost_mcp/knowledge_api.py
- src/ls_prepost_mcp/knowledge_commands.py
- src/ls_prepost_mcp/knowledge_index.py
- src/ls_prepost_mcp/macro_picks.py
- src/ls_prepost_mcp/native_binout_database.py
- src/ls_prepost_mcp/native_binout_scl.py
- src/ls_prepost_mcp/native_energy.py
- src/ls_prepost_mcp/native_energy_scl.py
- src/ls_prepost_mcp/native_history_mpp.py
- src/ls_prepost_mcp/program_bundle.py
- src/ls_prepost_mcp/programs.py
- src/ls_prepost_mcp/result_entities.py
- src/ls_prepost_mcp/result_macro_picks.py
- src/ls_prepost_mcp/results_target_tools.py
- src/ls_prepost_mcp/script_tools.py
- src/ls_prepost_mcp/server.py

The capture includes 241 Python files under src, tools/l3 and tools/run_l3.py, 8 post YAML scenarios and 10 project fixtures. The separate full snapshot covers the native_regression source selection under src, tools and tests plus pyproject.toml and uv.lock. Installed dependencies and interpreter bytes are outside both sets. The full snapshot covers 1049 files and has SHA-256 ed08ff321a57eb7c93a89650eaaa1a4977bca536499a5934aacf1e2fb02b2327. The raw source manifests before and after the CLI were byte-identical with SHA-256 592bde6ebcf0151818338ddf017643d4b5e675dc326df87f60c33d092e3bb5fd. The compact relevant path and hash map has SHA-256 ce8e00081cfee97bb03086d24ed831be9f68d26dcb661cead1e4b49d7f2d9e6c. Every captured product, scenario, fixture and harness source matched its Git blob after CRLF to LF normalization. Raw hashes depend on checkout line endings. The product change list compares Git blob identifiers.

Git reported a clean checkout before and after the run. The tracked HEAD patches including staged and unstaged changes were empty. The eight per-scenario records agreed on commit, source hashes, interpreter, package import root and clean status, with no Git errors. Source identities for four harness test files are recorded separately without counting test executions.

## Reproduction

Use a clean checkout of the recorded commit with compatible project dependencies. Python 3.11.15 was used here. Set PYTHONPATH to src and the checkout root, using the platform path separator. Direct the output to a fresh, disposable directory outside the checkout.

~~~sh
python -B tools/run_l3.py --agent oracle --domain post --out "$I09_NEW_OUTPUT"
~~~

Inspect all eight results and rerun the scenario checks on their saved workspaces. A successful CLI exit alone does not establish a pass. Job identifiers and raw hashes can differ on replay. The JSON records portable relative paths, LF-normalized source hashes and raw run hashes. Private capture files, including the curator script, raw results and CLI output, are retained separately.

## Limits

I09 remains partial at L1. The run used no external AI, LS-PrePost, GUI or solver. The reference tasks check Q03, Q06, Q07 and Q12. They do not verify render_fringe, validate version-specific native commands, launch a desktop renderer, run a native layer comparison or execute the four automation scenarios. Full 20-task runs with Claude and Codex remain outstanding. Acceptance criteria and release status are unchanged.
