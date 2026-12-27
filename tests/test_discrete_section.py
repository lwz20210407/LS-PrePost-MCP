"""Q06 signed raw channels, typed entity lists and independent native registries."""

import copy
import csv
import re
from pathlib import Path

import numpy as np
import pytest

from examples.workflows import discrete_section as client
from examples.workflows import discrete_section_scl as scl
from examples.workflows import registered_readback as shared
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.jobs import check_artifact
from ls_prepost_mcp.service import Service

ROT = 1065353216
FLAGS = [0, ROT, ROT, 0]
IDS = [31, 11, 21, 51]
TIME = [0., 0.5, 1.]
GROUPS = {"translation": [31, 51], "rotation": [11, 21]}


def fixture(root, flags=FLAGS, time=TIME, section_ids=(1,)):
    pytest.importorskip("lasso.dyna")
    from lasso.dyna.lsda_py3 import Lsda

    root.mkdir()
    path = root / "binout0005"
    file = Lsda(str(path), "w")
    for database, ids in (("deforc", IDS), ("secforc", list(section_ids))):
        prefix = "/" + database
        file.cd(prefix + "/metadata", 1)
        file.write("ids", Lsda.I4, ids)
        file.write("date", Lsda.I1, list(b"generated"))
        if database == "deforc" and flags is not None:
            file.write("irot", Lsda.I4, flags)
        for i, t in enumerate(time, 1):
            file.cd(prefix + f"/d{i:06d}", 1)
            file.write("time", Lsda.R8, [t])
            file.write("z_force", Lsda.R8, [t * uid for uid in ids])
            if database == "deforc":
                file.write("resultant_force", Lsda.R8, [-t * uid for uid in ids])
                file.write("displacement", Lsda.R8, [t * uid / 10 for uid in ids])
            else:
                file.write("total_force", Lsda.R8, [t * uid * 5 for uid in ids])
    file.close()
    return path


@pytest.mark.parametrize("db,component,requested,ids,columns,scale", [
    ("deforc", "resultant_force", [51, 31], [31, 51], [0, 3], -1.),
    ("deforc", "resultant_moment", None, [11, 21], [1, 2], -1.),
    ("deforc", "z_moment", [21], [21], [2], 1.),
    ("deforc", "relative_rotation", [11], [11], [1], 0.1),
    ("secforc", "z_force", None, [1], [0], 1.),
    ("secforc", "total_force", [1], [1], [0], 5.),
])
def test_read_named_channels_keep_stored_signed_values(tmp_path, db, component, requested, ids, columns, scale):
    source = fixture(tmp_path / "source")
    record = client.reference(source, db, component, requested)
    assert record["ids"] == ids and record["stored_columns"] == columns
    assert record["groups"] == (GROUPS if db == "deforc" else {"section": [1]})
    assert np.allclose(record["values"], np.outer(ids, TIME) * scale, rtol=1e-15, atol=0.)
    _, raw, _ = client.selector(db, component)
    work = tmp_path / "work"
    service = Service(Settings(work, allowed_roots=(source.parent,)))
    job = JobResult.model_validate(service.extract_database(str(source), db, raw, "as_stored",
                                                            entity_ids=ids, time_units="time"))
    result = shared.verify_reader(job, work, source, db, raw, "as_stored", "time", record)
    assert result["samples"] == 3 * len(ids)
    assert result["nonzero"] == 2 * len(ids)
    assert (result["minimum"] < 0.) == (scale < 0.)
    changed = copy.deepcopy(record)
    changed["values"][-1, -1] += 0.01
    with pytest.raises(ValueError, match="differ from stored"):
        shared.verify_reader(job, work, source, db, raw, "as_stored", "time", changed)


@pytest.mark.parametrize("component,ids", [
    ("resultant_moment", [31]), ("resultant_force", [11]), ("z_moment", [11, 51]),
    ("relative_rotation", [11, 11]), ("displacement", [True]), ("x_force", [31]),
])
def test_no_wrong_type_or_missing_column_substitution(tmp_path, component, ids):
    source = fixture(tmp_path / "source")
    with pytest.raises(ValueError):
        client.reference(source, "deforc", component, ids)


@pytest.mark.parametrize("flags", [None, [0, 1, 1, 0], [0, ROT, ROT, -1], [0, ROT], [0] * 4])
def test_no_inferred_rotational_registry(tmp_path, flags):
    source = fixture(tmp_path / "source", flags)
    with pytest.raises(ValueError, match="irot|No stored IDs"):
        client.reference(source, "deforc", "resultant_moment", None)


@pytest.mark.parametrize("db,component,groups,ids,token", [
    ("deforc", "resultant_moment", GROUPS, [11], "RESULTANT_MOMENT"),
    ("deforc", "displacement", GROUPS, [31, 51], "DISPLACEMENT"),
    ("deforc", "relative_rotation", GROUPS, [11, 21], "RELATIVE_ROTATION"),
    ("deforc", "x_moment", GROUPS, [21], "MOMENT_X"),
    ("secforc", "z_force", {"section": [1]}, [1], "FORCE_Z"),
    ("secforc", "total_force", {"section": [1]}, [1], "FORCE_TOTAL"),
])
def test_scl_selects_typed_registry_and_named_field(db, component, groups, ids, token):
    script = scl.program(Path("input_data"), db, component, dict(ids=ids, time=TIME, groups=groups))
    for name in ("samples.csv", "registry.csv"):
        assert script.index(f'fopen("{name}","w")') < script.index("SCLBinoutOpen(")
    enum = "BINOUT_" + db.upper() + "_"
    for count, key in scl.REGISTRIES[db].values():
        assert enum + count in script and enum + key in script
    assert script.count(enum + token + ",") == 2
    assert script.count("unwritten_or_unstable_array") == 2
    assert "if(found!=1)" in script and "if(p.id!=wanted[k])" in script
    for i, uid in enumerate(ids):
        assert f"wanted[{i}]={uid};" in script
    assert max(map(len, script.splitlines())) <= 240


@pytest.mark.parametrize("change", [
    {"database": "unknown"}, {"component": "resultant_force;exit"}, {"component": "z_moment"},
    {"staged": Path("a\nb")}, {"staged": Path("a" * 210)}, {"ids": [True]}, {"ids": [31, 31]},
    {"ids": [31, 11]}, {"time": []}, {"groups": {"translation": [31], "rotation": [31]}},
    {"groups": {"translation": [31]}}, {"groups": {"translation": [31], "rotation": [2_000_000_001]}},
])
def test_scl_rejects_unsupported_or_ambiguous_inputs(change):
    args = dict(staged=Path("input_data"), database="deforc", component="resultant_force")
    record = dict(ids=[31], time=TIME, groups=GROUPS)
    for key, value in change.items():
        (args if key in args else record)[key] = value
    with pytest.raises(ValueError):
        scl.program(**args, record=record)


@pytest.mark.parametrize("replacement", [None, [1, 51], [2, 31], [1, 99], [3, 31], ["translation", 31]])
def test_scl_registry_rejects_partial_duplicate_or_wrong_type(tmp_path, replacement):
    path = tmp_path / "registry.csv"
    rows = [[1, 31], [1, 51], [2, 11], [2, 21]]

    def write(values):
        with path.open("w", newline="", encoding="utf8") as stream:
            csv.writer(stream).writerows([["group_code", "entity_id"], *values])

    write(rows[::-1])
    scl.verify_registry(path, GROUPS)
    write(rows[1:] + ([replacement] if replacement else []))
    with pytest.raises(ValueError):
        scl.verify_registry(path, GROUPS)


@pytest.mark.parametrize("db,component,groups,ids", [
    ("deforc", "resultant_force", GROUPS, [31]),
    ("deforc", "resultant_moment", GROUPS, [11]),
    ("secforc", "z_force", {"section": [1]}, [1]),
])
def test_emitted_registry_passes_real_run_script_csv_validation(tmp_path, db, component, groups, ids):
    script = scl.program(Path("input_data"), db, component, dict(ids=ids, time=TIME, groups=groups))
    formats = re.findall(r'fprintf\(reg,"([^"]+)"', script)
    header, *rows = [item.replace("\\n", "\n") for item in formats]
    assert len(rows) == len(groups)
    content = header + "".join(pattern % uid for pattern, selected in zip(rows, groups.values(), strict=True)
                               for uid in selected)
    path = tmp_path / "registry.csv"
    path.write_text(content, encoding="utf8")
    assert check_artifact(path, "csv")["validated"]
    scl.verify_registry(path, groups)
