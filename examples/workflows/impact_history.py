"""Rebuild the public projectile example shown in the README, without running a solver.

Pass --source <directory>/d3plot and --output <new directory>. Supplying
--native-executable explicitly opts into a batch render. LS-PrePost 4.14 on
Windows uses the isolated desktop. All time and stress values are as stored.
"""

import argparse
import asyncio
import csv
import hashlib
import io
import json
import math
import shutil
from pathlib import Path

import numpy as np

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.include_impact import _local, _write
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.native.versions import require_capability

SOURCE = "https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile"
FAMILY = "2892505469e226bce7befdbaec2de459d118d4650ae12d28a57c7bb56726a4da"
UNIT = "as_stored"
TIME = 70.02
ELEMENT = 1722
STATES = 16


def sha(content):
    return hashlib.sha256(content).hexdigest()


def stage(source, directory):
    """Accept precisely the published family. Never execute or copy a sibling script."""
    plan = plan_family(source, root_guard((source.parent,)))
    names = ["d3plot", *(f"d3plot{i:02d}" for i in range(1, 17))]
    require([p.name for p in plan.paths] == names, "Expected d3plot and d3plot01 through d3plot16")
    snapshot = plan.capture()
    hashes = [r["sha256"] for r in snapshot.records]
    manifest = "".join(f"{n}\t{h}\n" for n, h in zip(names, hashes, strict=True))
    require(sha(manifest.encode("ascii")) == FAMILY, "Different projectile result family")
    directory.mkdir(parents=True)
    for path, digest in zip(plan.paths, hashes, strict=True):
        target = directory / path.name
        with path.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        require(sha(target.read_bytes()) == digest, "Source changed during staging")
    snapshot.verify()
    return snapshot, directory / "d3plot"


def reference(arrays):
    """Derive the final spatial maximum and that element's whole trace from the six components."""
    ids = np.asarray(arrays["element_solid_ids"])
    times = np.asarray(arrays["timesteps"], dtype=float)
    stress = np.asarray(arrays["element_solid_stress"], dtype=float)
    flags = np.asarray(arrays["element_solid_is_alive"])
    require(ids.shape == (5664,) and ids.dtype.kind in "iu" and np.unique(ids).size == 5664
            and np.all(ids > 0), "Expected distinct solid user IDs")
    require(times.shape == (STATES,) and np.isfinite(times).all() and np.all(np.diff(times) > 0)
            and times[0] <= TIME <= times[-1] and np.argmin(abs(times - TIME)) == STATES - 1,
            "Requested time must select the final stored state")
    # This file stores 0 for a deleted solid and the 1-based internal Part slot for a live solid.
    # Those slots are not confirmed keyword Part IDs.
    slots = np.asarray(arrays["element_solid_part_indexes"])
    require(slots.shape == ids.shape and slots.dtype.kind in "iu" and np.isin(slots, (0, 1)).all()
            and flags.shape == (STATES, ids.size) and np.all((flags == 0) | (flags == slots + 1))
            and stress.shape == (STATES, ids.size, 1, 6), "Unexpected definition of alive or solid sampling")
    mask = flags[-1].astype(bool)
    require(np.count_nonzero(mask) == 5050, "Unexpected active population")
    x, y, z, xy, yz, zx = np.moveaxis(stress[:, :, 0, :], -1, 0)
    values = np.sqrt(((x - y)**2 + (y - z)**2 + (z - x)**2) / 2 + 3 * (xy**2 + yz**2 + zx**2))
    live = values[-1, mask]
    require(np.isfinite(live).all(), "Missing final stress")
    maximum = ids[mask][live == live.max()]
    require(maximum.tolist() == [ELEMENT], "Expected one final maximum at solid 1722")
    idx = int(np.flatnonzero(ids == ELEMENT)[0])
    require(flags[:, idx].all() and np.isfinite(values[:, idx]).all(), "Peak solid needs a complete alive history")
    return times, values[:, idx]


def read_artifact(raw, work, operation, kind):
    job = JobResult.model_validate(raw)
    require(job.status == "succeeded" and job.operation == operation and job.job_id
            and len(job.artifacts) == 1 and not job.error, f"{operation} failed: {job.error}")
    item, = job.artifacts
    path = Path(item.path)
    require(item.kind == kind and item.verification == "verified" and path.is_absolute()
            and path.resolve(strict=True).parent == (work / "jobs" / job.job_id).resolve(strict=True)
            and path.is_file() and not path.is_symlink(), "Unexpected result location or verification")
    content = path.read_bytes()
    require(len(content) == item.size_bytes and sha(content) == item.sha256, "Result artifact changed")
    stored = json.loads((path.parent / "job.json").read_bytes())
    require(stored["job_id"] == job.job_id and stored["result"] == raw, "Persisted result mismatch")
    return job, content


def check_history(content, times, expected):
    data = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
    require(len(data) == STATES + 1 and data[0] == ["time", "value", "alive"]
            and all(len(row) == 3 and row[2] == "1" for row in data[1:]), "Expected 16 live stress samples")
    t, y = np.array([row[:2] for row in data[1:]], dtype=float).T
    require(np.array_equal(t, times) and np.isfinite(y).all() and np.all(y >= 0)
            and np.allclose(y, expected, rtol=1e-12, atol=0), "History disagrees with the stored stress tensors")
    peaks = (np.flatnonzero(y == y.max()) + 1).tolist()
    require(peaks == [15, 16], "Expected both equal maxima, without resampling")
    return y, peaks


def check_fringe(data, times, values):
    require(data["family_sha256"] == FAMILY and data["family"] == "solid"
            and data["quantity"] == "von_mises" and data["state"] == STATES and data["time"] == times[-1]
            and data["units"] == data["time_units"] == UNIT and data["requested_time"] == TIME
            and data["view"] == "isometric" and data["zoom"] == 0.55 and data["averaging"] == "none"
            and (data["total_in_scope"], data["alive"], data["deleted"]) == (5664, 5050, 614),
            "Different input, state, quantity or live population in native image")
    maximum = data["extrema"]["max"]
    label = data["image"]
    require(maximum["id"] == label["max_id"] == ELEMENT and maximum["state"] == STATES
            and data["extrema"]["count"] == 5050 and label["quantity"] == "von_mises"
            and data["titles"]["observed"] == "Projectile Penetrating Plate"
            and math.isclose(maximum["value"], values[-1], rel_tol=1e-12)
            and math.isclose(float(label["max"]), values[-1], rel_tol=1e-6),
            "The final live maximum, native legend and sampled curve disagree")


def chart(times, values):
    """Fixed engineering axes for this fingerprinted example. Preserve both times at the maximum."""
    require(len(times) == len(values) == STATES and times[0] == 0 and times[-1] < 72
            and np.all(np.diff(times) > 0) and np.all((0 <= values) & (values <= 0.02))
            and (np.flatnonzero(values == values.max()) + 1).tolist() == [15, 16], "Unexpected chart range")
    x0, width, y0, height = 99, 725, 386, 268
    points = [(x0 + width * t / 72, y0 - height * v / 0.02) for t, v in zip(times, values, strict=True)]
    s = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="472" viewBox="0 0 1200 472" '
        'role="img" aria-labelledby="title desc">',
        '<title id="title">弹丸穿板 · 1722 号实体单元的 von Mises 应力时程</title>',
        '<desc id="desc">16 个实际存储状态，第 15 和第 16 态并列最大。横轴时间和纵轴应力均保持原模型单位。</desc>',
        '<rect width="1200" height="472" fill="#fff"/>',
        '<g font-family="Inter,Segoe UI,Microsoft YaHei,PingFang SC,Noto Sans CJK SC,sans-serif" fill="#17324c">',
        '<path stroke="#087e83" stroke-width="5" d="M36 25v36"/>',
        '<text x="53" y="54" font-size="27" font-weight="700">实体单元 1722 · von Mises 应力时程</text>',
        '<text x="1154" y="53" font-size="18" text-anchor="end" fill="#476078">Projectile Penetrating Plate</text>',
        '<line x1="34" y1="80" x2="1162" y2="80" stroke="#cddbe5"/>',
        '<g fill="#486278" font-size="17" font-variant-numeric="tabular-nums">',
    ]
    for i in range(5):
        y = y0 - i * height / 4
        s.append(f'<path d="M{x0} {y}h{width}" stroke="#d7e2eb"/>')
        s.append(f'<text x="{x0 - 14}" y="{y + 6}" text-anchor="end">{i * 0.005:.3f}</text>')
    for i in range(0, 71, 10):
        x = x0 + width * i / 72
        s.append(f'<path d="M{x:.3f} {y0}v6" stroke="#809aab"/>')
        s.append(f'<text x="{x:.3f}" y="417" text-anchor="middle">{i}</text>')
    coords = " ".join(f"{x:.4f},{y:.4f}" for x, y in points)
    s.extend([
        '<text x="462" y="452" text-anchor="middle">时间（模型原单位）</text></g>',
        '<path d="M99 118V386H824" fill="none" stroke="#91a8b7" stroke-width="1.4"/>',
        f'<polyline points="{coords}" fill="none" stroke="#087e83" stroke-width="3.6" stroke-linejoin="round"/>',
    ])
    for i, (x, y) in enumerate(points, 1):
        color = "#b84c14" if i >= 15 else "#087e83"
        s.append(f'<circle cx="{x:.4f}" cy="{y:.4f}" r="5" fill="{color}" stroke="#fff" stroke-width="1.8">'
                 f'<title>第 {i} 态 · {times[i-1]:.8g} → {values[i-1]:.10g}</title></circle>')
    x, y = points[-1]
    s.extend([
        f'<path d="M{x + 8:.2f} {y:.2f}H862" stroke="#b84c14" stroke-width="1.7" stroke-dasharray="5 4"/>',
        '<path d="M872 114V420" stroke="#d5e0e9"/>',
        '<text x="902" y="142" font-size="19" font-weight="600">时程峰值</text>',
        f'<text x="900" y="191" fill="#ac4611" font-size="39" font-weight="700">{values.max():.8f}</text>',
        '<text x="902" y="226" font-size="18" fill="#526a80">第 15、16 态并列</text>',
        '<g font-size="18">',
        f'<text x="902" y="278">第 15 态　t = {times[-2]:.5f}</text>',
        f'<text x="902" y="314">第 16 态　t = {times[-1]:.5f}</text>',
        '<path d="M902 343H1154" stroke="#d5e0e9"/>',
        '<text x="902" y="379" fill="#087479">16 个状态均存活</text>',
        '<text x="902" y="411" fill="#526a80">应力与时间均未换算</text>',
        '</g></g></svg>',
    ])
    return ("\n".join(s) + "\n").encode("utf-8")


async def run(source, output, profile="compact", native_executable=None):
    source, output = _local(source), _local(output)
    require(profile in ("full", "compact"), "Use full or compact")
    require(not output.is_relative_to(source.parent), "Keep output outside the input folder")
    exe = _local(native_executable) if native_executable else None
    version = require_capability(exe, "batch")["file_version"] if exe else None
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    original, model = stage(source, work / "input")
    with reading_family(model, guard=root_guard((work,))) as reader:
        db = reader.open(state_array_filter=["timesteps", "element_solid_is_alive", "element_solid_stress"])
        times, expected = reference(db.arrays)
        async with connect(work, profile, exe) as session:
            common = dict(path=str(model), quantity="von_mises", units=UNIT, time_units=UNIT)
            raw = await call(session, profile, "extract_history", **common, domain="solid", entity_ids=[ELEMENT])
            history, csv_data = read_artifact(raw, work, "extract_history", "csv")
            require(history.data["total_samples"] == STATES and history.artifacts[0].metadata["entity_id"] == ELEMENT
                    and history.artifacts[0].metadata["quantity"] == common["quantity"]
                    and history.artifacts[0].metadata["units"] == dict(value=UNIT, time=UNIT), "Different history")
            values, peaks = check_history(csv_data, times, expected)
            image = None
            if exe:
                mode = "private_desktop" if version == "4.14.0.1" else "headless"
                raw = await call(session, profile, "render_fringe", **common, family="solid", time=TIME,
                                 render_mode=mode, view="isometric", zoom=0.55, averaging="none")
                fringe, image = read_artifact(raw, work, "render_fringe", "png")
                require(fringe.data["file_version"] == version and fringe.data["render_mode"] == mode,
                        "Unexpected native renderer")
                check_fringe(fringe.data, times, values)
    original.verify()
    artifacts = {"impact-history.csv": csv_data, "impact-history.svg": chart(times, values)}
    if image is not None:
        artifacts["impact-fringe.png"] = image
    for filename, content in artifacts.items():
        with (output / filename).open("xb") as f:
            f.write(content)
    report = dict(source=SOURCE, family_sha256=FAMILY, profile=profile, units=UNIT, time_units=UNIT,
                  element_id=ELEMENT, state=STATES, time=float(times[-1]), maximum=float(values.max()),
                  peak_states=peaks, peak_times=[float(times[i-1]) for i in peaks],
                  max_abs_history_error=float(np.max(abs(values - expected))),
                  history_job=history.job_id, native=None, files={k: sha(v) for k, v in artifacts.items()})
    if image is not None:
        report["native"] = dict(job=fringe.job_id, version=version, mode=mode,
                                maximum=fringe.data["extrema"]["max"], legend=fringe.data["image"],
                                max_abs_error=fringe.data["max_abs_error"])
    _write(output / "summary.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--native-executable", type=Path, help="Also render and verify the native image")
    result = asyncio.run(run(**vars(parser.parse_args())))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
