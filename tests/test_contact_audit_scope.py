"""Host-only comparison at the CFile dispatch boundary for two historical native campaigns."""
import json
import re

from ls_prepost_mcp.automation.recipes import ROOT as RECIPES
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.service import Service
from tests.contact_audit_scope import EV, check_projection, observations, sha


def test_only_the_reviewed_host_branches_changed(tmp_path):
    check_projection()
    record = observations()
    service = Service(Settings(tmp_path))
    for task in ("P06", "P09"):
        found = service.find_recipe(task_id=task, limit=50)
        assert record["discovery"][task] == sha(json.dumps(found, sort_keys=True, separators=(",", ":")).encode())


def test_replayed_entries_match_the_earlier_413_inputs_and_current_templates():
    record = observations()
    assert record["source"] == "4.13.0.1"
    assert record["absolute_source_path_replaced_only"] == "source.k"
    table = {(r["group"], r["case"]): r for r in record["rows"]}
    assert len(table) == len(record["rows"]) == 40
    assert sum(len(r["host"]) for r in table.values()) == record["host_checks"] == 50

    def verify(group, name, task, recipe, parameters, entry, model):
        row = table.pop((group, name))
        assert (row["task"], row["recipe"], row["parameters"]) == (task, recipe, parameters)
        assert row["entry"] == entry and row["model"] == model
        assert len(row["host"]) == (2 if group == "options" else 1)
        assert re.fullmatch("[a-f0-9]{64}", row["options"])
        for check in row["host"]:
            assert check["status"] == "succeeded" and check["check"] in ("passed", "failed")
            assert re.fullmatch("[a-f0-9]{64}", check["mesh"])
        template = (RECIPES / recipe / "template.cfile").read_text("utf8")
        # The measured Windows keyword workflow renders CRLF. Contact preparation joins lines with LF.
        text = render_cfile(template, parameters if task == "P06" else {})
        if task == "P09":
            text = text.replace("\n", "\r\n")
        assert row["script"] == sha(text.encode())

    for group in ("defaults", "options"):
        folder = EV / "p06-identified-contact-replay"
        for item in json.loads((folder / f"{group}.json").read_bytes())["runs"]:
            if item["file_version"] != record["source"]:
                continue
            for state in ("gap", "overlap"):
                observed = item[state]
                verify(group, f"{item['leaf']}/{state}", "P06", item["recipe"], item["parameters"],
                       "check_model" if group == "options" else "run_recipe", observed["model_sha256"])
    for mode, filename in (("t1", "entry"), ("t2", "recipes")):
        folder = EV / f"p09-model-audit-{mode}-replay"
        runs = json.loads((folder / f"{filename}.json").read_bytes())["runs"]
        run, = [r for r in runs if r["version"] == record["source"]]
        for name, case in run["cases"].items():
            params = {} if name == "full" else dict(thresholds=case["caller_thresholds"], coincident_tolerance=1e-6)
            verify("p09" + mode, name, "P09", "keyword_check" if mode == "t1" else "model_audit", params,
                   "check_model" if mode == "t1" else "run_recipe", case["source"])
    assert not table
