"""Native CSV semantics on a mixed deck, no installed executable."""
from pathlib import Path

import pytest

from examples.workflows.mesh_reference import HEADERS, validate

DECK = """*KEYWORD
*NODE
11,0,0,4.743377
29,3,0,4.743377
47,3,2,4.790658
55,0,2,4.790658
62,0,0,8
64,3,0,8
70,3,2,8
73,0,2,8
*PART
face
5,1,1
core
8,2,1
*ELEMENT_SHELL
21,5,11,29,47,55
*ELEMENT_SOLID
21,8,11,29,47,55,62,64,70,73
*SET_NODE_LIST_TITLE
left
1
11,29,47
*SET_NODE_LIST
3
29,47,55
*SET_PART_LIST
1
5,8
*SET_SHELL_LIST
1
21
*END
"""


@pytest.mark.parametrize("recipe,params,rows", [
    ("node_set_stats", dict(set_id=1), {"node_set.csv": "1,3,2,0.666666667,4.759137333",
                                       "nodes.csv": "47,3,2,4.790658\n29,3,0,4.743377\n11,0,0,4.743377"}),
    ("node_set_overlap", dict(first_id=1, second_id=3), {"overlap.csv": "1,3,3,3,2,4,1,1"}),
    ("part_bounds", dict(part_id=5), {"part_bounds.csv": "5,4,0,0,4.743377,3,2,4.790658,3,2,0.04728078842"}),
    ("shell_set_members", dict(set_id=1), {"shell_set.csv": "21,5"}),
    ("part_set_summary", dict(set_id=1), {"part_set.csv": "8,3,1\n5,2,1"}),
    ("part_connectivity", dict(part_id=8), {"connectivity.csv": "8,3,21,8,11,29,47,55,62,64,70,73"}),
    ("part_connectivity", dict(part_id=5), {"connectivity.csv": "5,2,21,4,11,29,47,55,0,0,0,0"}),
])
def test_part_set_validation(tmp_path: Path, recipe, params, rows):
    if not recipe.startswith("node_"):
        pytest.importorskip("ansys.dyna.core")
    model = tmp_path / "mixed.k"
    model.write_text(DECK, encoding="ascii")
    files = {name: tmp_path / name for name in rows}
    for name, path in files.items():
        path.write_text(f"{HEADERS[name]}\n{rows[name]}\n", encoding="ascii")
    result = validate(model, recipe, params, files)
    assert {k: v["row_count"] for k, v in result.items()} == {k: len(v.splitlines()) for k, v in rows.items()}
    for name, path in files.items():
        original = path.read_text(encoding="ascii")
        header, first, *remaining = original.splitlines()
        for wrong in ("", first + "\n" + first, first.rsplit(",", 1)[0] + ",9999"):
            path.write_text("\n".join([header, wrong, *remaining]), encoding="ascii")
            with pytest.raises(ValueError):
                validate(model, recipe, params, files)
        path.write_text(original, encoding="ascii")
