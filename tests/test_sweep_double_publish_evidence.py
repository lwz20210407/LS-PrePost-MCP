"""A09, offline only. Reconstruct each interrupted CSV/SVG publication and the serial comparison."""

import csv
import hashlib
import io
import json
import math
import re
from pathlib import Path
from xml.etree import ElementTree

from ls_prepost_mcp.automation.sweeps import _plot

FILES = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
HOST = FILES / "a09-host-grid"
RAW = (HOST / "double-publish.json").read_bytes().replace(b"\r\n", b"\n")
PROOF = json.loads(RAW)
RUN = PROOF["host"]
SERIAL = json.loads((FILES / "a09-serial-grid/observations.json").read_bytes())
ROWS = list(csv.DictReader((HOST / "interrupt-summary.csv").read_text(encoding="utf8").splitlines()))
VALUES = ("dx", "dy", "dz", "distance")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(data):
    return sha(json.dumps(data, sort_keys=True, allow_nan=False).encode())


def test_two_distinct_host_exits_followed_by_exactly_one_dispatch_per_row():
    assert sha(RAW) == "73c1038493f01da651d83d547d38d80367ea664ea68a5b07d9de78d45014ebd5"
    assert not re.search(rb"(?i)pythonwoking|[a-z]:[\\/]|appdata|users|/temp/", RAW)
    assert not any(PROOF[k] for k in ("formal_acceptance", "native_started", "solver_started"))
    assert RUN["head"] == "fa95be45cdcd25868549bc2e7f4ec1ce3fc82162" and RUN["files"] == 266
    assert RUN["workers"] == 2 and RUN["counts"] == {"succeeded": 49, "failed": 1}
    stages = RUN["stages"]
    assert [r["phase"] for r in stages] == ["seed", "csv", "svg", "resume", "repeat"]
    assert [r["exit_code"] for r in stages] == [0, 77, 78, 0, 0]
    assert [r["profile"] for r in stages] == ["full", "compact", "full", "compact", "full"]
    assert [r["terminal"] for r in stages] == [13, 26, 39, 50, 50]
    assert [r["manifest_rows"] for r in stages] == [13, 13, 26, 50, 50]
    assert [r["files"] for r in stages] == [26, 51, 77, 99, 99]
    assert [i for r in stages for i in r["requested"]] == list(range(50))
    assert [len(r["requested"]) for r in stages] == [13, 13, 13, 11, 0]
    for r in stages:
        assert sum(r["thread_counts"]) == len(r["requested"])
        assert len(r["thread_counts"]) == (2 if r["requested"] else 0)
    assert stages[0]["job_sha256"] == stages[1]["job_sha256"]
    assert stages[-1]["published"] == []
    for key in ("case_inventory_sha256", "snapshot_sha256", "job_sha256", "chart", "csv_sha256"):
        assert stages[-1][key] == stages[-2][key]


def render_prefix(n):
    """The prior run's complete table differs only by its plan. Preserve all pending input IDs."""
    summary = io.StringIO(newline="")
    writer = csv.DictWriter(summary, fieldnames=ROWS[0].keys())
    writer.writeheader()
    plotted = []
    for i, row in enumerate(ROWS):
        assert row["plan_sha256"] != RUN["plan"]
        fields = dict(row, plan_sha256=RUN["plan"])
        if i >= n:
            fields = {k: fields[k] for k in ("id", "start_id", "end_id", "plan_sha256", "model_sha256")}
            fields["status"] = "pending"
        writer.writerow(fields)
        point = dict(id=fields["id"], status=fields["status"])
        if point["status"] == "succeeded":
            point["values"] = {"distance": float(fields["distance"])}
        plotted.append(point)
    return summary.getvalue().encode("ascii"), _plot(plotted)


def test_each_publication_replays_the_expected_prefix_and_chart_gap():
    assert [len(s["published"]) for s in RUN["stages"]] == [2, 1, 3, 2, 0]
    snapshots = {i: render_prefix(i) for i in (13, 26, 39, 50)}
    files = ["summary.csv", "distance.svg"]
    written = [r for stage in RUN["stages"] for r in stage["published"]]
    assert written == [[n, name, sha(raw)] for n, pair in snapshots.items() for name, raw in zip(files, pair)]
    for stage, plotted in zip(RUN["stages"], [13, 13, 39, 50, 50], strict=True):
        assert stage["csv_sha256"] == sha(snapshots[stage["terminal"]][0])
        graph = snapshots[plotted][1]
        xml = ElementTree.fromstring(graph)
        assert stage["chart"] == {
            "sha256": sha(graph),
            "points": len(xml.findall(".//{*}circle")),
            "segments": sum("L" in p.attrib["d"] for p in xml.findall(".//{*}path")),
        }
        assert stage["chart"]["points"] == plotted - int(plotted > 24)
        assert stage["chart"]["segments"] == plotted - 1 - 2 * int(plotted > 24)
    assert sha(snapshots[50][1]) == SERIAL["svg_sha256"]


def test_host_measurements_match_original_serial_records_independently_of_plan_identity():
    old = PROOF["historical_serial"]
    assert old["different_source_paths"] and not old["rerun"] and old["files"] == 1476
    assert old["workers"] == SERIAL["workers"] == 1 and old["rows"] == 49
    assert old["parent"] != RUN["job"] and old["plan"] != RUN["plan"]
    for key in ("head", "version", "parent", "plan", "svg_sha256", "summary_sha256"):
        assert old[key] == SERIAL[key]
    assert RUN["model"] == SERIAL["model"] and RUN["table"] == identity(SERIAL["cases"])
    measured = {r["index"]: r for r in SERIAL["processes"]}
    assert set(measured) == set(range(50)) - {24}
    assert old["ordered_jobs_sha256"] == identity([measured[i]["job"] for i in sorted(measured)])
    errors = []
    for i, (row, case) in enumerate(zip(ROWS, SERIAL["cases"], strict=True)):
        assert row["id"] == case["id"]
        assert all(row[k] == str(v) for k, v in case["parameters"].items())
        if i == 24:
            assert row["status"] == "failed" and not any(row[k] for k in (*VALUES, "artifact", "sha256"))
            continue
        assert row["status"] == "succeeded" and row["artifact"] == f"c{i:02}/distance.csv"
        vals = [float(row[k]) for k in VALUES]
        assert vals == measured[i]["expected"] and vals[-1] == math.sqrt(sum(x * x for x in vals[:3]))
        errors.extend(abs(a - b) for a, b in zip(vals, measured[i]["values"], strict=True))
    assert len(errors) == old["values"] == 196
    assert max(errors) == old["max_abs"] < 4.328e-10
