"""The G04 disk reader forwards explicit 1-based integration points to the shared result reader."""

import numpy as np
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.entity_query import query_entities
from ls_prepost_mcp.service import Service
from tests.test_result_entities import partial, rejected
from tests.test_result_entities import scene as scene


def identify(service, source, point, kind="shell", quantity="sxx", source_kind="d3plot"):
    selector = dict(entity_type=kind, predicate=dict(kind="all"))
    units = "1" if quantity == "effective_plastic_strain" else "MPa"
    return query_entities(service, str(source), selector, source_kind, 3, quantity, units, stored_point=point)


@pytest.mark.parametrize("bad", [0, -1, False, True, 1.0, "1", 2000000001])
def test_stored_point_rejects_nonidentifiers_before_loading(bad):
    with pytest.raises(ValueError, match="stored_point"):
        identify(None, "unused", bad)


@pytest.mark.parametrize(
    "kind,quantity,source",
    [
        ("shell", "sxx", "keyword"),
        ("beam", "axial_force", "d3plot"),
        ("node", "velocity_x", "d3plot"),
        ("part", "kinetic_energy", "d3plot"),
        ("solid", None, "d3plot"),
    ],
)
def test_stored_point_cannot_be_ignored(kind, quantity, source):
    with pytest.raises(ValueError, match="stored_point"):
        identify(None, "unused", 1, kind, quantity, source)


@pytest.mark.parametrize("kind", ["shell", "tshell", "solid"])
def test_two_explicit_points_return_distinct_stored_components_and_receipts(scene, tmp_path, kind):
    db, _ = scene
    arrays = db.arrays
    if kind == "solid":
        for key in ("ids", "part_indexes", "node_indexes"):
            arrays["element_solid_" + key] = arrays["element_tshell_" + key]
    count = len(arrays["element_" + kind + "_ids"])
    stress = np.arange(count * 2 * 6, dtype=float).reshape(1, count, 2, 6)
    arrays["element_" + kind + "_stress"] = stress
    arrays["element_" + kind + "_effective_plastic_strain"] = stress[:, :, :, 2] / 100
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    source = tmp_path / "d3plot"
    for point in (1, 2):
        job = identify(service, source, point, kind, "syz")
        rows = partial(job)
        assert [r["result"]["value"] for r in rows] == stress[0, :, point - 1, 4].tolist()
        assert job["data"]["stored_point"] == point
        assert service.jobs.get(job["job_id"])["parameters"]["stored_point"] == point
        for row in rows:
            sampling = row["result"]["stored_sampling"]
            assert (
                sampling["kind"] == "stored_point" and sampling["index"] == point and sampling["count"] == 2
            )
        strain = identify(service, source, point, kind, "effective_plastic_strain")
        assert [r["result"]["value"] for r in partial(strain)] == (stress[0, :, point - 1, 2] / 100).tolist()
    rejected(identify(service, source, 3, kind), "1..2")
    if kind in ("shell", "tshell"):
        rejected(identify(service, source, None, kind), "specify stored_point")
    else:
        rows = partial(identify(service, source, None, kind))
        assert (
            rows[0]["result"]["value"] == 3
            and rows[0]["result"]["stored_sampling"]["kind"] == "mean_stored_points"
        )


def test_explicit_point_matches_q03_on_written_shells(tmp_path):
    pytest.importorskip("lasso.dyna")
    from lasso.dyna import ArrayType, D3plot

    from tests.test_field_metrics import write_synthetic

    seed = D3plot(str(write_synthetic(tmp_path / "d3plot")))
    stress = seed.arrays[ArrayType.element_shell_stress]
    seed.arrays[ArrayType.element_shell_stress] = np.concatenate([stress, stress + 2.5], axis=2)
    strain = seed.arrays[ArrayType.element_shell_effective_plastic_strain]
    seed.arrays[ArrayType.element_shell_effective_plastic_strain] = np.repeat(strain, 2, axis=2)
    root = tmp_path / "multi"
    root.mkdir()
    source = root / "d3plot"
    seed.write_d3plot(str(source))
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    result = identify(service, source, 2)
    assert result["status"] == "partial", result.get("error")
    field = service.extract_field(
        str(source), "shell", "sxx", state=3, mask="all", units="MPa", output_format="none", stored_point=2
    )
    assert field["status"] == "succeeded", field.get("error")
    assert [r["result"]["value"] for r in result["data"]["entities"]] == field["data"]["values"]
    assert field["data"]["values"][0] == 302.5
