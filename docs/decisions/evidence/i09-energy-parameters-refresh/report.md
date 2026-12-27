# I09 offline postprocessing references

## energy, curve metadata, parameter validation and selection changes

The oracle ran eight postprocessing scenarios on clean commit b946e7b515ffe656b47f4b25f36d8f148b241640. Each scenario made one production MCP tool call and zero other tool calls. The disk grader checked all eight unique jobs and 18 artifacts a second time without calling MCP again.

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

## Energy readback

Only the post08 contract changed among the eight scenarios. The previous three rows and 21 columns of energy_balance.csv retained every value. Each new sliding_ratio cell is empty because the input omitted sliding energy. The six rows and eight columns of part_energy.csv also retained their values. The two parts each report three strictly increasing timestamps with zero reversals and zero duplicates. The job response and summary.json carry the same checks.

## Source identity

The history index retains the original hashes for the previous reference at 8efc07c5290709cfabffbe11b0b29e7fccf75ac0. The list below covers Python product changes since that reference.

- src/ls_prepost_mcp/automation/model_audit.py
- src/ls_prepost_mcp/automation/native_keyword_audit.py
- src/ls_prepost_mcp/automation/recipes.py
- src/ls_prepost_mcp/compact_server.py
- src/ls_prepost_mcp/core/contracts.py
- src/ls_prepost_mcp/domain/model/deck.py
- src/ls_prepost_mcp/domain/model/geometry.py
- src/ls_prepost_mcp/domain/model/layouts.py
- src/ls_prepost_mcp/domain/model/loads.py
- src/ls_prepost_mcp/domain/model/materials.py
- src/ls_prepost_mcp/domain/model/operations.py
- src/ls_prepost_mcp/domain/model/parameters.py
- src/ls_prepost_mcp/domain/model/quality.py
- src/ls_prepost_mcp/domain/model/references.py
- src/ls_prepost_mcp/domain/model/schema.py
- src/ls_prepost_mcp/domain/model/scope.py
- src/ls_prepost_mcp/domain/model/selectors.py
- src/ls_prepost_mcp/domain/results/curves.py
- src/ls_prepost_mcp/domain/results/energy.py
- src/ls_prepost_mcp/domain/results/lasso_backend.py
- src/ls_prepost_mcp/domain/results/mpp_shards.py
- src/ls_prepost_mcp/energy_tools.py
- src/ls_prepost_mcp/gui_field_movie.py
- src/ls_prepost_mcp/model_recipes.py
- src/ls_prepost_mcp/model_target_tools.py
- src/ls_prepost_mcp/result_overview.py
- src/ls_prepost_mcp/script_tools.py
- src/ls_prepost_mcp/server.py
- src/ls_prepost_mcp/workflows.py

The capture includes 255 Python files under src, tools/l3 and tools/run_l3.py, 8 post YAML scenarios and 10 project fixtures. The separate full snapshot covers the native_regression source selection under src, tools and tests plus pyproject.toml and uv.lock. Installed dependencies and interpreter bytes are outside both sets. The full snapshot covers 1181 files and has SHA-256 56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b. The raw source manifests before and after the CLI were byte-identical with SHA-256 065e56af530527cdb9ca4e336ba8b04067dea3d034f768c1dd5cd6446d45df5f. The compact relevant path and hash map has SHA-256 cbaf139fefad2b611ada5517eccb39dcf8547f91a3688df5ce3da11079bdeb14. Every captured product, scenario, fixture and harness source matched its Git blob after CRLF to LF normalization. Raw hashes depend on checkout line endings. The product change list compares Git blob identifiers.

Git reported a clean checkout before and after the run. The tracked HEAD patches including staged and unstaged changes were empty. The eight per-scenario records agreed on commit, source hashes, interpreter, package import root and clean status, with no Git errors. Source identities for four harness test files are recorded separately without counting test executions.

## Reproduction

Use a clean checkout of the recorded commit with compatible project dependencies. Python 3.11.15 was used here. Set PYTHONPATH to src and the checkout root, using the platform path separator. Direct the output to a fresh, disposable directory outside the checkout.

~~~sh
python -B tools/run_l3.py --agent oracle --domain post --out "$I09_NEW_OUTPUT"
~~~

Inspect all eight results and rerun the scenario checks on their saved workspaces. A successful CLI exit alone does not establish a pass. Job identifiers and raw hashes can differ on replay. The JSON records portable relative paths, LF-normalized source hashes and raw run hashes. Private capture files, including the curator script, raw results and CLI output, are retained separately.

## Limits

I09 remains partial at L1. The run used no external AI, LS-PrePost, GUI or solver. The reference tasks check Q03, Q06, Q07 and Q12. They do not verify render_fringe, validate version-specific native commands, launch a desktop renderer, run a native layer comparison or execute the four automation scenarios. Full 20-task runs with Claude and Codex remain outstanding. Acceptance criteria and release status are unchanged.
