"""Generated force-report invariants. No external dataset or LS-PrePost executable needed."""
import csv
import hashlib
import json

import pytest

from tools import check_force_runs as checks


def collision_history(folder):
    """Construct a clock with a gap, a tied peak and asymmetric signed components."""
    path = folder / "rcforc"
    rows = [""] * 9
    for i, time in enumerate((0.0, .5, 2.0)):
        for side, sign in (("SURFA", 1), ("SURFB", -1)):
            x = [3, 0, -3][i] * sign
            y = [4, 0, -4][i] * sign
            rows.append(f"  {side}{48:12} time{time:12.5E}  x {x:12.5E}  y {y:12.5E}  z {0:12.5E}")
        rows.extend([""] * 2)
    path.write_text("\n".join(rows) + "\n", encoding="ascii", newline="\n")
    return path


def store_case(root, monkeypatch):
    case = "crash-d12-p15"
    folder = root / case
    folder.mkdir()
    path = collision_history(folder)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    monkeypatch.setattr(checks, "CASES", {case: (3, digest)})
    curves = checks.reference(path, case)
    report = folder / "report"
    report.mkdir()
    series = []
    for k, sign in ((0, 1), (1, -1)):
        records = curves[k]
        assert [r["time"] for r in records] == [0, .5, 2]
        assert [r["resultant_force"] for r in records] == [5, 0, 5]
        assert [r["impulse_x"] for r in records] == [0, .75*sign, -1.5*sign]
        assert [r["impulse_y"] for r in records] == [0, sign, -2*sign]
        item = checks.stats(k, records)
        assert item["peak"]["time"] == 0
        fp = report / f"rcforc-48-side-{k}.csv"
        with fp.open("w", encoding="utf8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=records[0])
            writer.writeheader()
            writer.writerows(records)
        item.update(csv=fp.name, sha256=hashlib.sha256(fp.read_bytes()).hexdigest())
        series.append(item)
    jobs = {name: dict(job_id=f"{i:032x}", backend="ls-dyna-ascii", sha256="a" * 64, native_comparison=None)
            for i, name in enumerate(("x_force", "y_force", "z_force", "resultant_force"), 1)}
    data = dict(database="rcforc", entity_id=48, force_unit="N", time_unit="s", impulse_unit="N*s",
                inputs={"rcforc": digest}, series=series[::-1], jobs=jobs, native_check=False, profile="compact")
    summary = report / "summary.json"
    summary.write_text(json.dumps(data), encoding="utf8")
    return path, summary, data


def test_independent_checker_preserves_contact_sides_and_uses_exact_nonuniform_integrals(tmp_path, monkeypatch):
    store_case(tmp_path, monkeypatch)
    result = checks.audit(tmp_path, tmp_path, profile="compact")
    assert (result["series"], result["rows"], result["jobs"]) == (2, 6, 4)
    assert not result["job_files_checked"] and not result["native_execution_verified"]
    assert checks.audit(tmp_path)["mode"] == "reference"


@pytest.mark.parametrize("error", ["source", "digest", "units", "side", "peak", "integral", "columns", "cell"])
def test_independent_checker_rejects_broken_evidence(tmp_path, monkeypatch, error):
    source, summary, data = store_case(tmp_path, monkeypatch)
    first = data["series"][0]
    if error == "source":
        source.write_bytes(source.read_bytes() + b"\n")
    elif error == "digest":
        first["sha256"] = "a" * 64
    elif error == "units":
        data["force_unit"] = "kN"
    elif error == "side":
        first["side"] = 0
    elif error == "peak":
        first["peak"]["time"] = 2.0
    elif error == "integral":
        first["impulse_xyz"][1] *= -1
    else:
        fp = summary.parent / first["csv"]
        rows = fp.read_text(encoding="utf8").splitlines()
        if error == "columns":
            rows[0] = rows[0].replace("x_force", "y_force")
        else:
            values = rows[2].split(",")
            values[1] = "0.01"
            rows[2] = ",".join(values)
        fp.write_text("\n".join(rows) + "\n", encoding="utf8")
        first["sha256"] = hashlib.sha256(fp.read_bytes()).hexdigest()
    summary.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(ValueError):
        checks.audit(tmp_path, tmp_path)
