"""Counterexamples for the bounded Q01 reader and independent native observation."""

import json
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from examples.workflows import inventory_observation as probe
from examples.workflows import inventory_readback as client


@pytest.fixture
def inventory():
    arrays = {
        "node_ids": np.arange(1, 17),
        "element_solid_ids": np.array([1, 2]),
        "element_solid_is_alive": np.array([[1, 0]]),
        "element_solid_history_variables": np.array([[[[3., 4.]], [[0., 0.]]]]),
        "element_shell_ids": np.array([7, 8]),
        "element_shell_is_alive": np.array([[2, 2]]),
        "element_shell_history_vars": np.array([[[[10.], [20.], [30.]], [[11.], [21.], [31.]]]]),
    }
    elements = dict(solid=dict(count=2, history_variables=2, deleted_at_last_state=1),
                    shell=dict(count=2, history_variables=1, deleted_at_last_state=0))
    data = dict(states=3, times=[0., 0.1, 0.2], elements=elements, part_title_mapping="internal_ordinal",
                parts=[dict(id=10, title="plate"), dict(id=55, title="bolt")], part_id_scope="stored_user_ids")
    # Native order deliberately differs. A deleted record's value carries no physical meaning.
    solid = dict(count=2, ids=[2, 1], channels={"1.1": [90., 3.], "2.1": [80., 4.]})
    shell = dict(count=2, ids=[8, 7],
                 channels={"1.LOWER": [11., 10.], "1.MIDDLE": [21., 20.], "1.UPPER": [31., 30.]})
    observed = dict(num_nodes=16, num_elements=4, num_states=3, num_parts=2, num_validparts=2,
                    current_state=3, times=[0., 0.1, 0.2], active=[7, 1, 8], num_active=3,
                    parts=[dict(id=55, title="bolt  "), dict(id=10, title="plate    ")],
                    elements=dict(shell=shell, solid=solid))
    return data, arrays, observed


def test_inventory_checks_by_id_and_reports_each_selector(inventory):
    result = client.compare(*inventory)
    assert result["states"] == 3 and result["max_abs_time_difference"] == 0
    assert result["parts"] == dict(confirmed=True, native_count=2, mapping="internal_ordinal")
    solid, shell = (result["elements"][key] for key in ("solid", "shell"))
    assert (solid["active"], solid["deleted"]) == (1, 1)
    assert solid["channels"]["2.1"] == dict(checked=1, matches=[1], max_abs_error=[0.])
    assert shell["channels"]["1.UPPER"] == dict(checked=2, matches=[3], max_abs_error=[0.])


@pytest.mark.parametrize("path,value,reason", [
    (("num_states",), True, "state count"),
    (("current_state",), 1, "state count"),
    (("times", 1), True, "time vector"),
    (("times", 1), float("nan"), "time vector"),
    (("times", 1), 0.11, "time axis"),
    (("num_nodes",), 17, "node count"),
    (("num_elements",), 5, "model-wide"),
    (("num_validparts",), 1, "Part list"),
    (("parts", 0, "title"), "plate", "titles differ"),
    (("parts", 0, "id"), 10, "duplicate native Part"),
    (("parts", 0, "id"), 2, "Part identities"),
    (("active",), [7, 2, 8], "population differs"),
    (("active",), [7, 8, 8], "duplicate active"),
    (("active",), [7, True, 8], "active element"),
    (("elements", "solid", "count"), 3, "native solid"),
    (("elements", "solid", "ids"), [1, 3], "Native IDs differ"),
    (("elements", "solid", "channels", "1.1"), [0.25, 0.25], "No stored point"),
    (("elements", "shell", "channels", "1.LOWER"), [10., 11.], "No stored point"),
    (("elements", "shell", "channels", "1.MIDDLE"), [20.], "Invalid native history"),
    (("elements", "shell", "channels", "1.UPPER"), [31., float("inf")], "Invalid native history"),
    (("elements", "shell", "channels"), {}, "Misaligned history"),
])
def test_native_mismatch_is_not_downgraded_to_a_warning(inventory, path, value, reason):
    row = inventory[2]
    for step in path[:-1]:
        row = row[step]
    row[path[-1]] = value
    with pytest.raises(ValueError, match=reason):
        client.compare(*inventory)


def test_no_cross_family_aliasing_of_model_wide_activity(inventory):
    _, arrays, observed = inventory
    arrays["element_shell_ids"][0] = 1
    observed["elements"]["shell"]["ids"][1] = 1
    with pytest.raises(ValueError, match="overlap"):
        client.compare(*inventory)


def test_titles_alone_do_not_grant_part_ownership(inventory):
    data, arrays, observed = inventory
    data.update(part_id_scope="unconfirmed_title_ids", part_title_mapping="unconfirmed")
    with pytest.raises(ValueError, match="Title-only"):
        client.compare(data, arrays, observed)
    data["parts"] = [dict(id=1, title=None), dict(id=2, title=None)]
    result = client.compare(data, arrays, observed)
    assert result["parts"]["confirmed"] is False and "mapping" not in result["parts"]
    assert result["elements"]["solid"]["deleted"] == 1


def test_ambiguous_layer_is_reported_without_inventing_a_unique_match(inventory):
    _, arrays, observed = inventory
    arrays["element_shell_history_vars"][:] = 0
    for values in observed["elements"]["shell"]["channels"].values():
        values[:] = [0., 0.]
    channels = client.compare(*inventory)["elements"]["shell"]["channels"]
    assert channels["1.UPPER"]["matches"] == [1, 2, 3]


def test_unknown_deletion_state_never_becomes_zero(inventory):
    data, arrays, observed = inventory
    del arrays["element_solid_is_alive"]
    data["elements"]["solid"]["deleted_at_last_state"] = None
    with pytest.raises(ValueError, match="deletion data"):
        client.compare(data, arrays, observed)


@pytest.mark.parametrize("key,value", [("count", True), ("count", -1), ("count", 200001),
                                       ("history_variables", 65), ("history_variables", 1.5)])
def test_inventory_is_bounded_before_launch(inventory, key, value):
    data = inventory[0]
    data["elements"]["solid"][key] = value
    with pytest.raises(ValueError):
        probe.parameters(data)


def test_embedded_script_observes_values_without_copying_the_reader(inventory, monkeypatch, tmp_path):
    data, arrays, observed = inventory
    settings = probe.parameters(data)
    assert settings == {"channels": {"solid": 2, "shell": 1}}
    commands = []
    queried = []

    def get(key, **args):
        queried.append((key, args))
        family = args.get("type")
        if key == "state_times":
            return observed["times"]
        if key == "validpart_ids":
            return [p["id"] for p in observed["parts"]]
        if key == "part_name":
            return next(p["title"] for p in observed["parts"] if p["id"] == args["id"])
        if key.startswith("num_") and key.endswith("_elements") and key not in ("num_active_elements", "num_elements"):
            return observed["elements"].get(key[4:-9], {}).get("count", 0)
        if key == "element_ids":
            return observed["elements"][family]["ids"]
        if key == "num_active_elements":
            return observed["num_active"]
        if key == "active_elements_ids":
            return observed["active"]
        if key.startswith("historyvar "):
            assert "id" not in args and args["ist"] == observed["current_state"]
            channel = key.removeprefix("historyvar ") + "." + str(args["ipt"])
            return observed["elements"][family]["channels"][channel]
        return observed[key]

    kinds = SimpleNamespace(SOLID="solid", SHELL="shell")
    points = SimpleNamespace(LOWER="LOWER", MIDDLE="MIDDLE", UPPER="UPPER")
    monkeypatch.setitem(sys.modules, "DataCenter", SimpleNamespace(get_data=get, Type=kinds, Ipt=points))
    monkeypatch.setitem(sys.modules, "LsPrePost", SimpleNamespace(execute_command=commands.append))
    monkeypatch.chdir(tmp_path)
    exec(probe.SCRIPT, {"PARAMETERS": settings})
    actual = json.loads((tmp_path / "inventory.json").read_bytes())
    assert commands == ["state 3"]
    assert sum(k == "active_elements_ids" for k, _ in queried) == 1
    assert [k for k, _ in queried if k.startswith("historyvar")] == [
        "historyvar 1", "historyvar 2", "historyvar 1", "historyvar 1", "historyvar 1"
    ]
    assert actual.pop("python") == list(sys.version_info[:2]) and actual == observed
    assert client.compare(data, arrays, actual) == client.compare(*inventory)
