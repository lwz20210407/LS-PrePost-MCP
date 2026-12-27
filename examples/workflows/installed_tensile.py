"""Prepare an installed round tensile specimen and check the prescribed grip motion.

Use an authorized 4.13 templates directory and a fresh external output folder.
Supply nominal engineering strain in percent and a nominal rate in reciprocal seconds.
The template uses mm, ms and kg. Integration here describes the input velocity
curve only. No measured specimen strain, material calibration or solver result.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.force_history import digest
from examples.workflows.installation_audit import candidate, compare_template, connect_inventory, inventory
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.jobs import fingerprint
from ls_prepost_mcp.native.versions import require_capability

ASSET = "template-c68cce6e99ea8f8b"
PINS = (
    "989c12230d523170a7122fa73805aeac020a0137025de0169d3da3dfcdcdafb7",
    "aa7534083ceca2e574797138f7028297ade637916ec2c2f364937cc483bbd7a9",
)
MESH = "4db3e905c1cdc6c62e43bdf5987330c5871130b6197da9bde11a516703610ac5"
XYZ = "4e0f4dd9a234148d0d7defa347d4aa206a10e4bd66499ee722a9442cd1f69491"
CURVE = "d208a1b942d22a77d394cec9548874124a9a6bdf9ca0aea6a037bd69fcae520e"
GRIPS = {
    1: "b9c75f798f7e7f82fc94307bb68b80229a4ce99ae28e0900a36a7c28940b4210",
    2: "d06a1f0c67328b4f4227f6ed00de00f31473dbed510b4f51dc888d030d65164e",
}
RATES = (1, 2, 5, 10, 20, 25, 50, 100)


def parameters(strain_percent, rate_per_s):
    require(type(strain_percent) is int and 1 <= strain_percent <= 30, "Use integer strain percent 1 to 30")
    require(type(rate_per_s) is int and rate_per_s in RATES, f"Select a nominal rate from {RATES} in 1/s")
    strain, rate = strain_percent / 100, rate_per_s / 1000
    duration = strain / rate * 1.05
    return dict(MAXE=strain, SRATE=rate, ENDTIM=duration, ADT=duration / 10000, MATID=9999, EOSID=0, NPLTC=40)


def motion(points, time_scale, velocity_scale, stop):
    """Integrate a nonnegative piecewise-linear velocity up to termination, clipping the final segment."""
    require(all(math.isfinite(x) and x > 0 for x in (time_scale, velocity_scale, stop)), "Invalid scales")
    require(len(points) >= 2 and points[0] == (0, 0), "Expected a stationary start")
    segments = []
    for (a, b), (x, y) in zip(points, points[1:]):
        require(math.isfinite(x) and math.isfinite(y) and x > a and y >= 0, "Invalid velocity curve")
        start, end = a * time_scale, x * time_scale
        require(math.isfinite(end) and end > start, "Invalid scaled time")
        if start < stop:
            width = min(stop, end) - start
            last = b + (y - b) * (width / (end - start))
            segments.append((b + last) * velocity_scale * width / 2)
    require(end >= stop, "Velocity curve does not cover termination")
    distance = math.fsum(segments)
    require(math.isfinite(distance) and distance > 0, "Invalid prescribed motion")
    return distance


def hash_values(values, dtype):
    return hashlib.sha256(np.asarray(values, dtype=dtype).tobytes()).hexdigest()


def inspect(path, values, *, exported=False):
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=0, max_files=1)
        require(not deck.warnings and not deck.includes, "Expected a flat keyword model")

        def field(keyword, key, expected):
            (card,) = deck.blocks(keyword)
            value = deck.get(card, key)
            parameter = isinstance(expected, str)
            target = values[expected] if parameter else expected
            require(
                isinstance(value.value, (int, float))
                and math.isclose(value.value, target, rel_tol=1e-12)
                and (exported or not parameter or (value.parameter or "").upper() == expected),
                f"Unexpected {keyword} {key}",
            )
            return value.value

        (part,) = deck.blocks("*PART")
        bindings = {f.name: f.value for f in deck.fields(part)}
        require(
            [bindings[k] for k in ("pid", "secid", "mid", "eosid")] == [1, 1, 9999, 0],
            "Unexpected part or material",
        )
        field("*SECTION_SHELL", "secid", 1)
        field("*SECTION_SHELL", "elform", 15)
        field("*MAT_*", "mid", 9999)
        duration = field("*CONTROL_TERMINATION", "endtim", "ENDTIM")
        field("*DATABASE_BINARY_D3PLOT", "npltc", "NPLTC")
        for key in ("ELOUT", "GLSTAT", "MATSUM", "NODFOR", "NODOUT"):
            field("*DATABASE_" + key, "dt", "ADT")
        field("*DATABASE_NODAL_FORCE_GROUP", "nsid", 2)
        field("*DEFINE_CURVE", "lcid", 1)
        for key in ("offa", "offo", "sidr", "dattyp", "lcint"):
            field("*DEFINE_CURVE", key, 0)
        time_scale = field("*DEFINE_CURVE", "sfa", "ENDTIM")
        velocity_scale = field("*DEFINE_CURVE", "sfo", "SRATE")
        (curve,) = deck.blocks("*DEFINE_CURVE")
        points = deck.points(curve)
        require(hash_values(points, "<f8") == CURVE, "Velocity table changed")
        travel = motion(points, time_scale, velocity_scale, duration)
        ids, xyz = geometry.nodes(deck)
        eids, pids, conn = geometry.elements(deck, "*ELEMENT_SHELL", 4)
        ni, ei = np.argsort(ids), np.argsort(eids)
        links = np.column_stack((eids[ei], pids[ei], conn[ei])).astype("<i8")
        mesh = hashlib.sha256(ids[ni].astype("<i8").tobytes() + links.tobytes()).hexdigest()
        require(
            len(ids) == 769 and len(eids) == 662 and mesh == MESH and np.isfinite(xyz).all(), "Mesh changed"
        )
        require(exported or hash_values(xyz[ni], "<f8") == XYZ, "Reference coordinates changed")
        positions = dict(zip(ids, xyz, strict=True))
        groups = {}
        for card in deck.blocks("*SET_NODE_LIST"):
            sid = deck.get(card, "sid").value
            members = sorted(deck.members(card))
            require(
                sid not in groups and hash_values(members, "<i8") == GRIPS.get(sid),
                "Grip node membership changed",
            )
            sign = 1 if sid == 1 else -1
            require(
                len(members) == 15 and all(sign * positions[i][1] > 0 for i in members), "Wrong grip side"
            )
            groups[sid] = len(members)
        require(groups.keys() == GRIPS.keys(), "Missing grip")
        signs = {}
        for card in deck.blocks("*BOUNDARY_PRESCRIBED_MOTION*"):
            require(card.name == "*BOUNDARY_PRESCRIBED_MOTION_SET", "Unexpected prescribed motion")
            for key in deck.layout(card).rows:
                row = {f.name: f.value for f in deck.fields(card, key)}
                sid = row["nsid"]
                require(
                    sid not in signs
                    and [row[k] for k in ("dof", "vad", "lcid", "vid", "birth")] == [2, 0, 1, 0, 0]
                    and row["death"] >= duration,
                    "Unexpected grip velocity or duration",
                )
                signs[sid] = row["sf"]
        require(signs == {1: 1, 2: -1}, "Expected opposed grip motions")
        return dict(
            nodes=len(ids),
            shells=len(eids),
            mesh_sha256=mesh,
            grip_sizes=groups,
            prescribed_travel_mm=travel,
            prescribed_opening_mm=2 * travel,
            end_ms=duration,
            curve_end_ms=points[-1][0] * time_scale,
        ), xyz[ni].copy()


def artifact(work, result, name):
    path = work / "jobs" / result["job_id"] / name
    (item,) = [a for a in result["artifacts"] if Path(a["path"]).name == name]
    require(
        path.is_relative_to(work)
        and path.resolve(strict=True) == path == Path(item["path"])
        and item["kind"] == ("keyword" if name.endswith(".k") else "json")
        and (
            (item.get("verification") == "verified" and item.get("size_bytes") == path.stat().st_size)
            if "verification" in item
            else item.get("validated") is True and item.get("size") == path.stat().st_size
        )
        and digest(path) == item["sha256"],
        "Artifact identity changed",
    )
    return path


async def generate(work, root, profile, values):
    async with connect_inventory(work, profile, root, None) as session:
        catalog = await call(session, profile, "list_installation_assets")
        (entry,) = [r for r in catalog["templates"] if r["id"] == ASSET]
        sources = inventory(dict(templates=[entry], filters=[]), root)[ASSET]
        require(tuple(r["sha256"] for r in sources) == PINS, "Template or usage file changed")
        rows = await call(
            session, profile, "find_recipe", query="tensile", task_id="A08", include_candidates=True, limit=50
        )
        (row,) = [r for r in rows if r.get("resource", {}).get("id") == ASSET]
        ref = candidate(entry, sources, row)["reference"]
        description = await call(session, profile, "describe_installed_template", template_id=ASSET)
        require(compare_template(row, description) == len(values), "Parameter schema changed")
        request = dict(
            values={key: values[key] for key in ("SRATE", "MAXE")}, units="mm-ms-kg", native_check=False
        )
        result = await call(session, profile, "run_recipe", recipe=ref, parameters=request)
    require(result["operation"] == "run_recipe" and result["status"] == "succeeded", "Generation failed")
    data = result["data"]
    info = data["recipe"]
    require(
        info["parameters"] == request
        and info["reference"] == ref
        and info["tier"] == "candidate"
        and info["versions_verified"] == []
        and info["l2_case"] is None
        and info["origin"] == "installation"
        and info["actual_values"] == data["parameters"] == values
        and data["inputs"] == sources
        and data["solver_validated"] is data["native_mesh_verified"] is False
        and data["native_reopen"] == "not_requested",
        "Unexpected parameter evaluation or validation scope",
    )
    model = artifact(work, result, "model.k")
    params = artifact(work, result, "parameters.json")
    require(json.loads(params.read_bytes()) == values, "Parameter file changed")
    return sources, result["job_id"], model, params


def checked_runtime(caps, sha256):
    # This additional best-effort runtime is restricted to the tested Windows build.
    known = caps["version"] in ("4.10", "4.11", "4.12", "4.13")
    extra = (
        caps["version"] == "4.14"
        and caps["file_version"] == caps["fixed_file_version"] == caps["product_version"] == "4.14.0.1"
        and sha256 == "7d3e6c93b531e439df1514922acadfc4d410831f83faa2c5a4bef1aecc427cd2"
    )
    require(
        caps["batch"] is True and caps["version_source"] == "file_version_resource" and (known or extra),
        "Unrecognized batch runtime",
    )
    return dict(file_version=caps["file_version"], sha256=sha256, policy=caps["policy"])


async def run(
    template_root, output, strain_percent, rate_per_s, *, profile="compact", native_executable=None
):
    values = parameters(strain_percent, rate_per_s)
    require(profile in ("compact", "full"), "Unknown profile")
    root, output = Path(template_root).absolute(), Path(output).absolute()
    root_guard((root,))(root)
    root_guard((output.parent,))(output)
    require(
        root.is_dir()
        and root == root.resolve(strict=True)
        and output == output.resolve()
        and not output.is_relative_to(root.parent),
        "Use a fresh folder outside the installation",
    )
    exe = None
    if native_executable is not None:
        exe = Path(native_executable).resolve(strict=True)
        caps = require_capability(exe, "batch")
        runtime = checked_runtime(caps, digest(exe))
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    sources, job, model, params = await generate(work, root, profile, values)
    before = [fingerprint(p) for p in (model, params)]
    host, xyz = inspect(model, values)
    report = dict(
        profile=profile,
        generation=job,
        template_sha256=PINS[0],
        usage_sha256=PINS[1],
        strain_percent=strain_percent,
        rate_per_s=rate_per_s,
        units="mm-ms-kg",
        parameters=values,
        model_sha256=digest(model),
        parameters_sha256=digest(params),
        host=host,
        solver_validated=False,
        native=None,
    )

    def unchanged():
        require(all(fingerprint(Path(r["path"])) == r for r in [*sources, *before]), "Input changed")

    unchanged()
    if exe:
        async with connect(work, profile, exe) as session:
            runs = {}
            for op in ("inspect_model", "export_keyword"):
                unchanged()
                result = await call(session, profile, op, model=str(model))
                directory = work / "jobs" / result["job_id"]
                recorded = json.loads((directory / "job.json").read_bytes())
                require(
                    result["status"] == recorded["status"] == "succeeded"
                    and recorded["action"] == op
                    and recorded["job_id"] == result["job_id"]
                    and recorded["backend"] == "lsprepost"
                    and digest(directory / "input_data") == report["model_sha256"],
                    "Native model identity changed",
                )
                proc = recorded["process"]
                require(
                    proc["graphics"] is False
                    and proc["returncode"] == 0
                    and not proc["diagnostics"]
                    and Path(proc["argv"][0]).resolve(strict=True) == exe
                    and proc["argv"][1:] == ["c=" + str(directory / "commands.cfile"), "-nographics"]
                    and proc["capabilities"]["file_version"] == runtime["file_version"],
                    "Unexpected batch process",
                )
                require(
                    result["data"]["counts"] == {"nodes": 769, "elements": 662, "states": 1}
                    and result["data"]["part_ids"] == [1],
                    "Native model counts or parts changed",
                )
                runs[op] = result["job_id"]
        exported = artifact(work, result, "model.k")
        fields, coords = inspect(exported, values, exported=True)
        delta = float(np.max(np.abs(coords - xyz)))
        require(
            len(set(runs.values())) == 2
            and fields == host
            and delta <= 1e-5
            and digest(exe) == runtime["sha256"],
            "Export or executable changed",
        )
        report["native"] = dict(
            runtime=runtime, jobs=runs, exported_sha256=digest(exported), max_coordinate_error_mm=delta
        )
        unchanged()
    result_path = output / "summary.json"
    with result_path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--strain-percent", type=int, required=True)
    parser.add_argument("--rate-per-s", type=int, choices=RATES, required=True)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--native-executable", type=Path, help="Opt into two serial headless batch checks")
    args = parser.parse_args()
    report = asyncio.run(run(**vars(args)))
    print(args.output / "summary.json")
    print(args.output / "work" / "jobs" / report["generation"] / "model.k")
