"""Independent literal-token reference for registered ASCII NODOUT table families."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tools.fetch_corpus import entries, load_registry, plain_path, read_catalogs, resolve
from tools.public_corpus_preflight import directory_snapshot

CASES = [
    ("result.ansyshelp-ansys-com__doc-assets.4_2_Post_Plot_curve", 121, 1),
    ("result.jascott4427__PILLARS-LSDyna.Bolt_B_Explicit", 1001, 2),
    ("result.pranavduraisamy__helmet-fit-bayes-opt.bo-runs.run0.drop", 251, 1),
    ("result.pranavduraisamy__helmet-fit-bayes-opt.bo-runs.run0.pendulum", 251, 1),
    ("result.zenodo__18598355.FEMU_Taylor.03_mat_CS_artificial", 669, 21),
    ("result.zenodo__18598355.FEMU_Taylor.21_mat_JC_real", 429, 21),
]
# Independent whole-row grammar and Decimal conversion, without the product slicer or map.
COMPONENTS = [f"{axis}_{quantity}" for quantity in ["displacement", "velocity", "acceleration"] for axis in "xyz"]
ROTATION_COMPONENTS = [
    "x_rotation", "y_rotation", "z_rotation",
    "x_angular_velocity", "y_angular_velocity", "z_angular_velocity",
    "x_angular_acceleration", "y_angular_acceleration", "z_angular_acceleration",
]
NUMERIC = re.compile(r"(?P<mantissa>[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+))"
                     r"(?:(?:[eEdD](?P<exponent>[+-]?[0-9]+))|(?P<implicit>[+-][0-9]{3}))?")
ROWS = {width: re.compile(r"(?P<node>[^\r\n]{10})"
                         + "".join(rf"(?P<field{index}>[^\r\n]{{12}})" for index in range(width))
                         + r" *") for width in (9, 12)}


def literal_number(token):
    match = NUMERIC.fullmatch(token)
    assert match is not None, "Invalid literal NODOUT number"
    exponent = match["exponent"] or match["implicit"]
    normalized = match["mantissa"] + ("E" + exponent if exponent else "")
    try:
        exact = Decimal(normalized)
        value = float(exact)
    except (InvalidOperation, OverflowError, ValueError) as error:
        raise ValueError("Unrepresentable literal NODOUT number") from error
    assert exact.is_finite() and math.isfinite(value), "Nonfinite literal NODOUT number"
    assert value != 0 or exact.is_zero(), "Literal NODOUT number underflows float64"
    return value


def components_for(table_kind):
    if table_kind == "translation":
        return COMPONENTS
    if table_kind == "rotation":
        return ROTATION_COMPONENTS
    raise ValueError("table_kind must be translation or rotation")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def literal_reference(path, table_kind="translation"):
    components_for(table_kind)
    times, ids, values = [], [], {}
    current_time, current_kind, legend = None, None, False
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if "{BEGIN LEGEND}" in line:
                legend = True
            if "{END LEGEND}" in line:
                legend = False
                continue
            if legend:
                continue
            match = re.search(r"\(\s*at time\s+(\S+)\s*\)", line)
            if match:
                current_time, current_kind = literal_number(match[1]), None
                continue
            if line.lstrip().casefold().startswith("nodal point"):
                current_kind = "translation" if "x-disp" in line.casefold() else "rotation"
                if current_kind == table_kind:
                    times.append(current_time)
                continue
            if current_kind is None or not line.strip():
                continue
            # Full-line captures fence all nine/twelve E12 tokens, so a full-width
            # implicit exponent cannot merge with an adjacent ID, sign or number.
            # Every captured field is normalized independently, even in unselected
            # tables; no partial match, ignored numeric tail or product slicer.
            width = 12 if current_kind == "translation" else 9
            record = ROWS[width].fullmatch(line.rstrip("\r\n"))
            assert record is not None and "\t" not in line, "Malformed literal NODOUT row"
            identity = record["node"].strip()
            assert re.fullmatch(r"[0-9]+", identity) and int(identity) > 0
            node = int(identity)
            fields = [literal_number(record[f"field{index}"].strip()) for index in range(width)]
            if current_kind == "translation" and node not in ids:
                ids.append(node)
            if current_kind != table_kind:
                continue
            key = current_time, node
            assert key not in values
            values[key] = fields[:9] if table_kind == "translation" else fields
    return times, ids, values


def verify_case(corpus, output, case, *, table_kind="translation"):
    components = components_for(table_kind)
    corpus_id, frames, nodes = case
    registry = load_registry()
    source = plain_path(resolve(entries(registry)[corpus_id], corpus) / "nodout")
    before, listing = sha(source), directory_snapshot([source])
    catalog, _ = read_catalogs(registry, corpus)
    assert before == catalog[source.relative_to(corpus).as_posix()]["sha256"]
    times, ids, expected = literal_reference(source, table_kind)
    assert len(times) == frames and len(ids) == nodes
    service = Service(Settings(output / "work", allowed_roots=(corpus, output)))
    curves = []
    for index, component in enumerate(components):
        result = service.extract_database(str(source), "nodout", component, "declared_source_quantity",
                                          time_units="declared_source_time")
        assert result["status"] == "succeeded", result["error"]
        data = result["data"]
        assert result["backend"] == "ls-dyna-ascii" and data["source_kind"] == "ascii"
        assert data["ids"] == ids and data["stored_columns"] == list(range(nodes))
        assert data["entity_metadata"]["deletion_validity"] == "unknown"
        assert data["entity_metadata"]["rotation_exported"] is (table_kind == "rotation")
        assert not data["entity_metadata"]["alive_mask_available"] and data["source_sha256"] == before
        artifact = result["artifacts"][0]
        csv_path = Path(artifact["path"])
        assert sha(csv_path) == artifact["sha256"]
        with csv_path.open(newline="", encoding="utf8") as stream:
            reader = csv.DictReader(stream)
            assert reader.fieldnames == ["time", "entity_id", component]
            actual = [(float(r["time"]), int(r["entity_id"]), float(r[component])) for r in reader]
        wanted = [(time, node, expected[time, node][index]) for time in times for node in ids]
        assert actual == wanted
        curves.append(dict(component=component, frames=frames, nodes=nodes, compared_values=len(actual), exact=True))
    assert sha(source) == before and directory_snapshot([source]) == listing
    return dict(corpus_id=corpus_id, member="nodout", table_kind=table_kind,
                sha256=before, size_bytes=source.stat().st_size,
                source_unchanged=True, source_directory_unchanged=True, stored_ids=ids, curves=curves,
                deletion_validity="unknown", native_executed=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--table-kind", choices=("translation", "rotation"), default="translation",
                        help="Select nine literal fields; default preserves the translation-only comparison")
    args = parser.parse_args()
    corpus, output = plain_path(args.corpus), args.output.resolve()
    if output.exists():
        parser.error("--output must be fresh")
    output.mkdir(parents=True)
    cases = []
    for index, case in enumerate(CASES):
        cases.append(verify_case(corpus, output / str(index), case, table_kind=args.table_kind))
        print(case[0], "verified", flush=True)
    report = dict(cases=cases, table_kind=args.table_kind, native_executed=False,
                  scope="Literal source-token comparison; no native L2")
    (output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf8")
    print(json.dumps(dict(cases=len(cases), compared_values=sum(c["compared_values"] for p in cases for c in p["curves"]))))


if __name__ == "__main__":
    main()
