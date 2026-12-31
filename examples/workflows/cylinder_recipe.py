"""A07/A08. Inspect and replay the pinned public LS-OPT shell cylinder recording.

Supply the teaching archive explicitly. Preview unless --native-executable is set.
Run as python -m examples.workflows.cylinder_recipe. No LS-OPT or solver execution.
"""

import argparse
import asyncio
import hashlib
import io
import json
import math
import os
import re
import tarfile
from pathlib import Path, PureWindowsPath

import numpy as np

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.includes import is_network
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.program_bundle import identity

URL = "https://lsdyna.synopsys.com/wp-content/uploads/2025/03/lsprepost.tar.gz"
ARCHIVE = "74c157c60000515e93966ab6f38d26e7d5b149f26f856d6561155d6ebe1c3299"
FILES = {
    "cylinder.cfile": "f5bebb9433aac1beb386b06d08879ce48e8d696999c5508e87ea44d0d00ac514",
    "para01.cfile": "939a199aa63d80675c46ba3f720f5a76fe77db3b4d07d03a508d93484dfcba72",
}
DEFAULTS = {"radius": 75.0, "length": 200.0, "around": 190, "along": 80}
KEYS = {"radius": "radius", "length": "c_length", "around": "elerad", "along": "elelength"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked(path, *, new=False):
    anchor = Path(path).absolute()
    require(
        not is_network(str(anchor))
        and not PureWindowsPath(str(anchor)).is_reserved()
        and ".." not in anchor.parts
        and all(":" not in s for s in anchor.parts[1:]),
        "Use a direct local path",
    )
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    root_guard((anchor.parent,) if new else roots or (anchor.parent,))(anchor)
    require(anchor.resolve() == anchor, "Linked or redirected paths are unsupported")
    if new:
        require(not os.path.lexists(anchor), "Use a new output directory")
    else:
        require(anchor.is_file(), "Use a regular input file")
    return anchor


def inputs(path):
    """Read two pinned regular members in memory. Never unpack or execute the project."""
    require(path.stat().st_size == 10986, "Expected the published LS-OPT archive")
    with path.open("rb") as stream:
        content = stream.read(10987)
    require(sha(content) == ARCHIVE, "Archive differs from the reviewed source")
    members = {}
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as archive:
        for name, want in FILES.items():
            entry = archive.getmember(name)
            require(entry.isfile() and 0 < entry.size < 512, "Only small regular commands are accepted")
            data = archive.extractfile(entry).read()
            require(sha(data) == want, "Unexpected source member")
            members[name] = data
    return members["cylinder.cfile"], members["para01.cfile"]


def settings(radius=75.0, length=200.0, around=190, along=80):
    require(
        all(type(x) in (float, int) and 1e-3 <= x <= 1e5 for x in (radius, length)),
        "Radius and length must be finite and in 0.001..100000 in stored length units",
    )
    require(
        type(around) is int
        and type(along) is int
        and 3 <= around <= 4096
        and along >= 1
        and around * along <= 100000,
        "Expected 3..4096 circumferential cells, positive axial count and at most 100000 shells",
    )
    return dict(radius=float(radius), length=float(length), around=around, along=along)


def bind(parameters, values):
    require(sha(parameters) == FILES["para01.cfile"], "Use unmodified parameter definitions")
    require(set(values) == set(DEFAULTS), "Specify the four cylinder inputs")
    values = settings(**values)
    rows = []
    for key, line in zip(KEYS, parameters.splitlines(keepends=True), strict=True):
        prefix = (f"parameter {KEYS[key]} ").encode()
        require(line == prefix + str(DEFAULTS[key]).encode() + b"\n", "Unexpected recording default")
        rows.append(prefix + str(values[key]).encode() + b"\n")
    return b"".join(rows)


def validate_mesh(values, node_ids, xyz, elements, parts, conn):
    """Reconstruct ring/sector cells without assuming the mesher's node or element numbering."""
    r, length, n, m = [values[k] for k in ("radius", "length", "around", "along")]
    node_count = n * (m + 1)
    require(
        xyz.shape == (node_count, 3)
        and np.isfinite(xyz).all()
        and len(node_ids) == node_count
        and len(set(node_ids)) == node_count
        and np.all(node_ids > 0),
        "Invalid cylinder nodes",
    )
    require(
        conn.shape == (n * m, 4)
        and len(elements) == n * m
        and len(set(elements)) == n * m
        and np.all(elements > 0)
        and len(parts) == n * m
        and np.all(parts == 1),
        "Unexpected shell count, IDs or part",
    )
    x, y, z = xyz.T
    axial = np.rint(x * m / length).astype(np.int64)
    radial = np.hypot(y, z)
    angle = np.arctan2(z, y)
    step = 2 * math.pi / n
    sector = np.rint((angle - angle[0]) / step).astype(np.int64) % n
    error = (angle - angle[0] - sector * step + math.pi) % (2 * math.pi) - math.pi
    require(
        np.all((axial >= 0) & (axial <= m)) and np.max(abs(x - axial * length / m)) <= length * 2e-6,
        "Incorrect length or axial spacing",
    )
    require(
        np.max(abs(radial - r)) <= r * 2e-6 and np.max(abs(error)) <= 3e-6,
        "Incorrect radius or angular spacing",
    )
    location = {int(uid): (int(a), int(b)) for uid, a, b in zip(node_ids, axial, sector, strict=True)}
    require(len(set(location.values())) == node_count, "Missing or repeated ring node")
    index = {int(uid): i for i, uid in enumerate(node_ids)}
    visited = set()
    quads = []
    for face in conn:
        require(
            len(set(face)) == 4 and all(uid in location for uid in face), "Invalid or missing shell corner"
        )
        corners = [location[uid] for uid in face]
        levels = {a for a, b in corners}
        slots = {b for a, b in corners}
        start = min(levels)
        starts = [b for b in slots if (b + 1) % n in slots]
        require(
            levels == {start, start + 1} and len(slots) == 2 and len(starts) == 1,
            "Shell jumps a ring or sector",
        )
        require(
            all(
                (a == c) != (b == d)
                for (a, b), (c, d) in zip(corners, corners[1:] + corners[:1], strict=True)
            ),
            "Crossed shell sides",
        )
        cell = (start, starts[0])
        require(cell not in visited, "Duplicate shell cell")
        visited.add(cell)
        quads.append([index[uid] for uid in face])
    points = xyz[np.asarray(quads)]
    a, b, c, d = points.transpose(1, 0, 2)
    first = np.cross(b - a, c - a)
    second = np.cross(c - a, d - a)
    normals = first + second
    radial_sign = np.sum(normals[:, 1:] * points.mean(axis=1)[:, 1:], axis=1)
    require(np.all(radial_sign > 0) or np.all(radial_sign < 0), "Inconsistent shell orientation")
    area = float((np.linalg.norm(first, axis=1) + np.linalg.norm(second, axis=1)).sum() / 2)
    polygon_area = 2 * n * r * length * math.sin(math.pi / n)
    require(math.isclose(area, polygon_area, rel_tol=1e-5), "Cylinder surface area mismatch")
    return dict(
        nodes=node_count,
        shells=n * m,
        rings=m + 1,
        boundary_edges=2 * n,
        part=1,
        normal="outward" if radial_sign[0] > 0 else "inward",
        max_radius_error=float(max(abs(radial - r))),
        max_axial_error=float(max(abs(x - axial * length / m))),
        area=area,
        reference_area=polygon_area,
    )


def read_mesh(path, values):
    require(
        path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= 32 * 1024 * 1024,
        "Invalid mesh artifact",
    )
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_files=1, max_references=0)
        require(
            not deck.includes and not deck.warnings and len(deck.files) == 1, "Unexpected mesh dependencies"
        )
        require(
            set(b.name for b in deck.blocks()) <= {"*KEYWORD", "*NODE", "*ELEMENT_SHELL", "*END"},
            "Expected only nodes and shells",
        )
        ids, xyz = geometry.nodes(deck)
        elements, parts, conn = geometry.elements(deck, "*ELEMENT_SHELL", 4)
    return validate_mesh(values, ids, xyz, elements, parts, conn)


def classify(raw, source, probe_ok):
    """Check the exact expanded LS-PrePost recording. Never execute user recording text."""
    require(0 < len(raw) <= 1024**2 and b"\0" not in raw, "Use a UTF-8 command recording up to 1 MiB")
    lines = raw.decode("utf-8-sig").splitlines()
    body = source.decode("ascii").splitlines()
    fields = {}
    labels = []
    retained = []
    for n, line in enumerate(lines, 1):
        command = line.strip(" \t")
        label = "comment" if not command or command.startswith("$") else "unverified"
        if command in {"ac", "top", "bottom", "left", "right", "back", "front", "home", "isometric x"}:
            label = "view"
        if label == "unverified":
            retained.append((n, command))
        labels.append(label)
    expected = [
        "new",
        body[2],
        "openc",
        None,
        None,
        None,
        None,
        body[4],
        body[5],
        None,
        body[7],
        body[9],
        'runscript "complete.scl"',
        "exit",
    ]
    kinds = [
        "start",
        "empty",
        "expanded_load",
        *["parameter"] * 4,
        "target",
        "clear",
        "mesh",
        "accept",
        "output",
        "probe",
        "end",
    ]
    if len(retained) == len(expected):
        for index, key in enumerate(KEYS, 3):
            token = retained[index][1]
            numeric = r"[0-9]+(?:\.[0-9]+)?" if key in ("radius", "length") else r"[1-9][0-9]{0,5}"
            m = re.fullmatch(rf"parameter {KEYS[key]} ({numeric})", token)
            if m and len(m[1]) <= 24:
                fields[KEYS[key]] = m[1]
                expected[index] = f"parameter {KEYS[key]} {m[1]}"
        if len(fields) == 4:
            expected[9] = re.sub(r"&(\w+)", lambda m: fields[m[1]], body[6])
        for (n, cmd), want, kind in zip(retained, expected, kinds, strict=True):
            if want == cmd and (kind != "probe" or probe_ok):
                labels[n - 1] = kind
    unknown = [i for i, label in enumerate(labels, 1) if label == "unverified"]
    defaults = None
    if not unknown and retained:
        defaults = settings(
            float(fields["radius"]),
            float(fields["c_length"]),
            int(fields["elerad"]),
            int(fields["elelength"]),
        )
    return dict(
        sha256=sha(raw),
        classification=labels,
        unverified=unknown,
        defaults=defaults,
        status="recognized" if defaults else "needs_review",
    )


def recipe(program, values, strip_view):
    require(sha(program) == FILES["cylinder.cfile"], "Unrecognized command source")
    settings(**values)
    parts = program.splitlines(keepends=True)
    require(parts[8].strip() == b"ac", "Unexpected view step")
    if strip_view:
        del parts[8]
    return b"".join(parts).decode("ascii")


def write_json(path, item):
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(item, f, ensure_ascii=False, allow_nan=False, indent=2)
        f.write("\n")


SKELETON = '''"""Opt-in L2 replay using the original teaching archive and explicit executable."""
import asyncio
import json
import os
from pathlib import Path

import pytest

from examples.workflows.cylinder_recipe import run


def test_cylinder_mesh(tmp_path):
    if not os.getenv("LSPP_CYLINDER_ARCHIVE") or not os.getenv("LSPP_EXECUTABLE"):
        pytest.skip("Set both teaching archive and LS-PrePost executable")
    plan = json.loads(Path(__file__).with_name("recipe.json").read_text(encoding="utf8"))
    replay = asyncio.run(run(Path(os.environ["LSPP_CYLINDER_ARCHIVE"]), tmp_path / "replay",
                             native_executable=Path(os.environ["LSPP_EXECUTABLE"]),
                             strip_view=plan["strip_view"], **plan["parameters"]))
    assert replay["status"] == "succeeded"
    assert replay["bundle_sha256"] == plan["bundle_sha256"]
    assert replay["geometry"]["nodes"] == plan["counts"]["nodes"]
    assert replay["geometry"]["shells"] == plan["counts"]["elements"]
    assert replay["geometry"]["normal"] == "outward"
'''


def native_result(job, work, plan, exe, code, parameters):
    data = job.data
    require(
        job.operation == "run_script"
        and job.status == "succeeded"
        and job.backend == "lsprepost"
        and not job.error
        and re.fullmatch("[0-9a-f]{32}", job.job_id or "")
        and data["context"] == "batch"
        and data["language"] == "cfile"
        and data["counts"] == plan["counts"]
        and data["bundle_sha256"] == plan["bundle_sha256"]
        and data["requested_source"] == code == data["rendered_source"]
        and not data["native_echo"]["errors"]
        and not data["native_echo"]["decoding_lossy"],
        f"Native command or model contract failed: {job.error}",
    )
    folder = work / "jobs" / job.job_id
    require(folder.resolve(strict=True) == folder, "Unexpected native job folder")
    for filename in ("job.json", "program.cfile", "para01.cfile", "lsppout"):
        f = folder / filename
        require(f.resolve(strict=True) == f and f.is_file(), "Unexpected native file")
    record = json.loads((folder / "job.json").read_bytes())
    proc = record["process"]
    require(
        record["action"] == "execute_native_program"
        and record["status"] == "succeeded"
        and record["job_id"] == job.job_id
        and record["parameters"]["sha256"] == plan["bundle_sha256"]
        and not record["inputs"]
        and proc["pid"] > 0
        and proc["returncode"] == 0
        and not proc["graphics"]
        and not proc["timed_out"]
        and not proc["diagnostics"]
        and proc["argv"] == [str(exe), "c=" + str(folder / "commands.cfile"), "-nographics"]
        and proc["capabilities"]["version"] == plan["version"]
        and not proc["configuration"]["source_modified"]
        and digest(exe) == plan["executable_sha256"],
        "Unexpected native execution",
    )
    require(
        (folder / "program.cfile").read_bytes() == code.encode("ascii")
        and (folder / "para01.cfile").read_bytes() == parameters,
        "Changed command or dependency",
    )
    (artifact,) = job.artifacts
    path = folder / "lsppout"
    require(
        artifact.kind == "keyword"
        and artifact.verification == "verified"
        and Path(artifact.path) == path
        and artifact.size_bytes == path.stat().st_size
        and artifact.sha256 == digest(path),
        "Mesh identity or file type differs",
    )
    measurement = read_mesh(path, plan["parameters"])
    require(
        measurement["normal"] == "outward" and digest(path) == artifact.sha256, "Reversed or modified mesh"
    )
    return dict(job_id=job.job_id, mesh_sha256=artifact.sha256, geometry=measurement, pid=proc["pid"])


async def run(
    archive,
    output,
    *,
    radius=None,
    length=None,
    around=None,
    along=None,
    recording=None,
    profile="compact",
    native_executable=None,
    strip_view=False,
):
    """Review a recording and prepare one bounded cylinder recipe or explicitly replay it."""
    require(profile in ("full", "compact"), "Use compact or full")
    archive = checked(archive)
    output = checked(output, new=True)
    source, defaults = inputs(archive)
    raw = None
    conversion = None
    parameters = DEFAULTS
    if recording is not None:
        from examples.workflows.record_to_recipe import COMPLETE_SHA256

        recording = checked(recording)
        require(
            recording.suffix.lower() == ".cfile" and recording.stat().st_size <= 1024**2,
            "Use a .cfile recording",
        )
        raw = recording.read_bytes()
        marker = recording.with_name("complete.scl")
        probe_ok = (
            marker.resolve() == marker
            and marker.is_file()
            and marker.stat().st_size < 2048
            and digest(marker) == COMPLETE_SHA256
        )
        conversion = classify(raw, source, probe_ok)
        parameters = conversion["defaults"]
        strip_view = True
    output.mkdir(parents=True)
    if conversion is not None:
        with (output / "recording.txt").open("xb") as f:
            f.write(raw)
        if parameters is None:
            review = dict(status="needs_review", recording=conversion, executed=False)
            write_json(output / "summary.json", review)
            return review
    changes = dict(radius=radius, length=length, around=around, along=along)
    values = settings(**{k: (v if v is not None else parameters[k]) for k, v in changes.items()})
    code = recipe(source, values, strip_view)
    bound = bind(defaults, values)
    n, m = values["around"], values["along"]
    counts = dict(nodes=n * (m + 1), elements=n * m, states=1)
    plan = dict(
        profile=profile,
        parameters=values,
        strip_view=strip_view,
        source_url=URL,
        archive_sha256=ARCHIVE,
        program_sha256=sha(code.encode("ascii")),
        dependency_sha256=sha(bound),
        counts=counts,
        model_units="as_stored",
        scope="Mesh only. No solver, impact result or LS-OPT operation.",
    )
    exe = None
    if native_executable is not None:
        exe = checked(native_executable)
        cap = require_capability(exe, "batch")
        require(
            cap["version_source"] == "file_version_resource"
            and cap["version"] in ("4.10", "4.11", "4.12", "4.13"),
            "Use a supported LS-PrePost executable",
        )
        plan.update(version=cap["version"], executable_sha256=digest(exe))
    work = output / "work"
    work.mkdir()
    dependency = work / "para01.cfile"
    with dependency.open("xb") as f:
        f.write(bound)
    spec = dict(
        language="cfile",
        code=code,
        dependencies=[dict(path=str(dependency), name="para01.cfile")],
        outputs=[dict(name="lsppout", kind="keyword")],
        expected_counts=counts,
    )

    def unchanged():
        require(
            archive.resolve() == archive
            and digest(archive) == ARCHIVE
            and dependency.resolve() == dependency
            and dependency.read_bytes() == bound,
            "Inputs changed since preparation",
        )
        if recording is not None:
            require(
                recording.resolve() == recording
                and recording.read_bytes() == raw
                and marker.resolve() == marker
                and digest(marker) == COMPLETE_SHA256,
                "Recording or probe changed",
            )
        if exe:
            require(exe.resolve() == exe and digest(exe) == plan["executable_sha256"], "Executable changed")

    async with connect(work, profile, exe) as session:
        prepared = await call(session, profile, "prepare_native_program", **spec)
        data = prepared["data"]
        (dep,) = data["dependencies"]
        require(
            prepared["status"] == "prepared"
            and prepared["action"] == "prepare_native_program"
            and data["rendered_source"] == code
            and data["expected_counts"] == counts
            and data["outputs"] == spec["outputs"]
            and dep["name"] == "para01.cfile"
            and dep["sha256"] == sha(bound)
            and dep["size"] == len(bound)
            and data["script_references"] == {"program.cfile": ["para01.cfile"], "para01.cfile": []}
            and identity(code.encode("ascii"), data) == data["sha256"],
            "Unexpected prepared recording",
        )
        plan.update(preview_job_id=prepared["job_id"], bundle_sha256=data["sha256"])
        unchanged()
        write_json(output / "recipe.json", plan)
        with (output / "test_replay.py").open("x", encoding="utf8", newline="\n") as f:
            f.write(SKELETON)
        result = dict(**plan, status="prepared", recording=conversion, executed=False)
        if exe:
            job = JobResult.model_validate(
                await call(session, profile, "run_script", context="batch", launch_mode="c", **spec)
            )
            result.update(native_result(job, work, plan, exe, code, bound), executed=True, status="succeeded")
    unchanged()
    if exe:
        mesh = work / "jobs" / result["job_id"] / "lsppout"
        with mesh.open("rb") as src, (output / "cylinder.k").open("xb") as dst:
            dst.write(src.read())
        require(digest(output / "cylinder.k") == result["mesh_sha256"], "Published mesh differs")
    write_json(output / "summary.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--recording", type=Path)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    for key in KEYS:
        parser.add_argument("--" + key, type=float if key in ("radius", "length") else int)
    parser.add_argument("--native-executable", type=Path)
    report = asyncio.run(run(**vars(parser.parse_args())))
    print(json.dumps(report, indent=2, allow_nan=False))
    if report["status"] == "needs_review":
        raise SystemExit(2)
