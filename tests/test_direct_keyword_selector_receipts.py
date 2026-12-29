"""Verify typed reference selection handoff to P04, P08 and the native A05 pick."""

import hashlib
import json
import math
import re
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"


def test_direct_keyword_node_selector_and_macro_pick():
    raw = (EVIDENCE / "g03-direct-keyword/observations.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "645a0600d0d832a62948e50282159d46a39c4babc6654393d3461e11b998f4d9"
    data = json.loads(raw)
    request = data["request"]
    assert data["task"] == "G03.4" and request["version"] == "413" and request["native"]
    assert request["source"]["head"] == "c1ae39fcc59439969260116627242b035634da0f"
    assert request["source"]["snapshot"] == "dbb3388d708f0d2308b6c979446442df89b390a039677d52ebe7a3e5ac4b8f56"
    assert request["source"]["count"] == 1451
    assert request["model"] == "c9d298652eac96ca5c2970b34d74e1106ae0d16bcd536ad22c898c6a8ab229f6"
    assert set(request["sources"]) == {"mainboltaexpl.k", "includes.k", "bolted_connection_a.k", "control_explicit.k"}
    assert request["sources"]["bolted_connection_a.k"] == "409f5168355c5f364c87557e70b6ec7076f44d3441450150b11bb8263ae16794"
    center = [4.369087, 0.0, -7.277787]
    predicate = dict(kind="sphere", center=center, radius=0.01)
    selector = dict(entity_type="node", configuration="reference", validity="all", state=None, predicate=predicate)
    assert request["selector"] == selector
    assert request["create"] == dict(op="create_set", kind="node", sid=90011, selector=selector)
    assert request["move"] == dict(op="transform_nodes", translate=[0.0001, 0.0, 0.0], selector=selector)
    missing = data["incomplete_input"]
    assert (missing["status"], missing["missing"], missing["node"]) == ("partial", "tLoad", 200004)
    full, compact = data["runs"]
    assert (full["profile"], compact["profile"]) == ("full", "compact")
    jobs = {missing["job"]}
    for run in full, compact:
        assert set(run["jobs"]) == set(run["manifests"]) == {
            "create_entities", "mesh_ops", "query_entities", "prepare_native_program", "execute_native_program",
        }
        assert all(re.fullmatch("[a-f0-9]{64}", value) for value in run["manifests"].values())
        assert all(re.fullmatch("[a-f0-9]{32}", value) for value in run["jobs"].values())
        jobs.update(run["jobs"].values())
        start, end = run["coordinates"]
        assert start == [4.369087, 4.08902e-7, -7.277787] and math.dist(start, center) < 0.01
        assert end == [start[0] + 0.0001, *start[1:]]
        assert run["unchanged_nodes"] == 1945 and run["members"] == [200004]
        assert run["macro_pick"] == dict(entity_type="node", entity_id=200004, job_id=run["jobs"]["query_entities"])
        process = run["native"]
        assert process["returncode"] == 0 and process["pid"] > 0 and process["process_isolation"] == "windows_job"
        assert process["timed_out"] is process["graphics"] is False
        assert run["source_config_preserved"] is True
    assert len(jobs) == 11
    for key in ("created", "translated", "selection"):
        assert full[key] == compact[key] and re.fullmatch("[a-f0-9]{64}", full[key])
    assert full["created"] != full["translated"]
