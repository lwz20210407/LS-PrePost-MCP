"""An empty element registry can raise before the embedded selection probe starts."""

import json
from types import SimpleNamespace

import pytest

from ls_prepost_mcp.embedded import BeamSafeDataCenter

TYPES = SimpleNamespace(SHELL=2, SOLID=3, BEAM=1)


def bridge(tmp_path, counts, tables, beams=0):
    def get(key, *, type=None):
        if key == "element_ids":
            if type not in tables:
                raise SystemError("NULL registry")
            return tables[type]
        return counts[key]

    (tmp_path / "beam-count.json").write_text(json.dumps(beams))
    return BeamSafeDataCenter(SimpleNamespace(Type=TYPES, get_data=get), tmp_path)


@pytest.mark.parametrize("active", ["shell", "solid"])
def test_skip_only_known_zero_length_tables(tmp_path, active):
    counts = {f"num_{label}_elements": int(active == label) for label in ("shell", "solid", "beam")}
    selected = getattr(TYPES, active.upper())
    proxy = bridge(tmp_path, counts, {selected: [102]})
    for kind in (TYPES.SHELL, TYPES.SOLID, TYPES.BEAM):
        assert list(proxy.get_data("element_ids", type=kind)) == ([102] if kind == selected else [])
    assert proxy.beams == {}


@pytest.mark.parametrize("invalid", [False, -1, 0.0, "0", None, 1])
def test_stale_or_invalid_live_beam_count_never_proves_empty(tmp_path, invalid):
    with pytest.raises(ValueError, match="count"):
        bridge(tmp_path, {"num_beam_elements": invalid}, {})


def test_nonempty_native_table_failures_remain_errors(tmp_path):
    counts = {"num_beam_elements": 0, "num_shell_elements": 1}
    proxy = bridge(tmp_path, counts, {})
    with pytest.raises(SystemError, match="NULL registry"):
        proxy.get_data("element_ids", type=TYPES.SHELL)
    with pytest.raises(SystemError, match="NULL registry"):
        bridge(tmp_path, {"num_beam_elements": 1}, {}, beams=1)


def test_truncated_table_and_repeated_native_ids_rejected(tmp_path):
    counts = {"num_beam_elements": 0, "num_solid_elements": 2}
    proxy = bridge(tmp_path, counts, {TYPES.SOLID: [1]})
    with pytest.raises(ValueError, match="count"):
        proxy.get_data("element_ids", type=TYPES.SOLID)
    with pytest.raises(ValueError, match="count"):
        bridge(tmp_path, {"num_beam_elements": 1}, {TYPES.BEAM: [55, 55]}, beams=1)
