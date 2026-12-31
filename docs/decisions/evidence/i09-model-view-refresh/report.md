# I09 offline postprocessing references

## model editing, recording, sweep restoration and part centering update

The oracle ran eight postprocessing scenarios on clean commit bef512af57451997b5e8d4d7428a240ae78e9236. Each scenario made one production MCP tool call and zero other tool calls. The disk grader checked all eight unique jobs and 18 artifacts a second time without calling MCP again.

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

The history index retains the original hashes for the previous reference at 96193f8e751803798e18cda395880a4608af084b. The list below covers Python product changes since that reference.

- src/ls_prepost_mcp/automation/recorded_recipes.py
- src/ls_prepost_mcp/automation/sweeps.py
- src/ls_prepost_mcp/domain/model/_identity.py
- src/ls_prepost_mcp/domain/model/contacts.py
- src/ls_prepost_mcp/domain/model/fields.py
- src/ls_prepost_mcp/domain/model/joints.py
- src/ls_prepost_mcp/domain/model/loads.py
- src/ls_prepost_mcp/domain/model/materials.py
- src/ls_prepost_mcp/domain/model/mesh.py
- src/ls_prepost_mcp/domain/model/operations.py
- src/ls_prepost_mcp/domain/model/references.py
- src/ls_prepost_mcp/domain/model/renumber.py
- src/ls_prepost_mcp/domain/model/sets.py
- src/ls_prepost_mcp/knowledge.py
- src/ls_prepost_mcp/knowledge_commands.py
- src/ls_prepost_mcp/view_state.py
- src/ls_prepost_mcp/view_tools.py

The capture includes 241 Python files under src, tools/l3 and tools/run_l3.py, 8 post YAML scenarios and 10 project fixtures. The separate full snapshot covers the native_regression source selection under src, tools and tests plus pyproject.toml and uv.lock. Installed dependencies and interpreter bytes are outside both sets. The full snapshot covers 1066 files and has SHA-256 e1ebf1d58ce85a8b9ab94f205300158756bfd5b40f8ea3cf75bea2514fcfb3e1. The raw source manifests before and after the CLI were byte-identical with SHA-256 d804363b1b2e7e3b6f7b1c9e291882096a04ebee06f509f7f22f196d817f29ec. The compact relevant path and hash map has SHA-256 6d5b62771f1eca7f9f7fb7da71b8c45bc7d6be57eabedb2a6e092aa339086b44. Every captured product, scenario, fixture and harness source matched its Git blob after CRLF to LF normalization. Raw hashes depend on checkout line endings. The product change list compares Git blob identifiers.

Git reported a clean checkout before and after the run. The tracked HEAD patches including staged and unstaged changes were empty. The eight per-scenario records agreed on commit, source hashes, interpreter, package import root and clean status, with no Git errors. Source identities for four harness test files are recorded separately without counting test executions.

## Reproduction

Use a clean checkout of the recorded commit with compatible project dependencies. Python 3.11.15 was used here. Set PYTHONPATH to src and the checkout root, using the platform path separator. Direct the output to a fresh, disposable directory outside the checkout.

~~~sh
python -B tools/run_l3.py --agent oracle --domain post --out "$I09_NEW_OUTPUT"
~~~

Inspect all eight results and rerun the scenario checks on their saved workspaces. A successful CLI exit alone does not establish a pass. Job identifiers and raw hashes can differ on replay. The JSON records portable relative paths, LF-normalized source hashes and raw run hashes. Private capture files, including the curator script, raw results and CLI output, are retained separately.

## Limits

I09 remains partial at L1. The run used no external AI, LS-PrePost, GUI or solver. The reference tasks check Q03, Q06, Q07 and Q12. They do not verify render_fringe, validate version-specific native commands, launch a desktop renderer, run a native layer comparison or execute the four automation scenarios. Full 20-task runs with Claude and Codex remain outstanding. Acceptance criteria and release status are unchanged.
