import json

import pytest

from examples.workflows import layer_evidence as evidence


def test_known_pairs_require_same_build_family_and_frame():
    data = json.loads(evidence.PROOF.read_bytes())
    assert len(evidence.index()) == 25
    for probe in data["probes"]:
        if probe["case"] not in ("s3", "s5"):
            continue
        records = data["datasets"][probe["results"]]
        version = data["profiles"][probe["profile"]]["file_version"]
        args = [records, version, probe["state"], probe["time"], probe["part_id"], "stress_x"]
        for label, point in probe["mapping"].items():
            known = evidence.check_pair(*args, label, point)
            assert known["tensor_probe"] == probe["probe"] and known["candidates"] == [point]
            with pytest.raises(ValueError, match="Q03 measured"):
                evidence.check_pair(*args, label, point % probe["stored_points"] + 1)
        with pytest.raises(ValueError, match="time"):
            evidence.check_pair(*args[:3], 0.0, *args[4:], "mid", 1)
        for index, other in [(0, [{**records[0], "sha256": "0" * 64}, *records[1:]]),
                             (1, "4.99.0.1"), (2, probe["state"]-1), (4, 4000), (5, "effective_plastic_strain")]:
            revised = args.copy()
            revised[index] = other
            assert evidence.check_pair(*revised, "mid", 1) is None


def test_known_ambiguous_point_and_tampered_proof_are_rejected(tmp_path, monkeypatch):
    data = json.loads(evidence.PROOF.read_bytes())
    with pytest.raises(ValueError, match="ambiguous"):
        evidence.check_pair(data["datasets"]["solid-int"], "4.13.0.1", 1, 0.0, 3000, "von_mises", "mid", 1)
    path = tmp_path / "observations.json"
    path.write_text("{}", encoding="utf8")
    monkeypatch.setattr(evidence, "PROOF", path)
    with pytest.raises(ValueError, match="evidence changed"):
        evidence.index()


def test_recheck_all_user_ids_after_render(tmp_path):
    known = next(v for v in evidence.index().values() if v["tensor_probe"] == "s5-413" and v["layer"] == "inner")
    uid = "0" * 32
    file = tmp_path / "work/jobs" / uid / "native.csv"
    file.parent.mkdir(parents=True)
    report = dict(known, jobs={"render": uid}, quantity="stress_z", family="shell", native_selector="INNER",
                  alive=8, native_rows=8, mask="stored_alive")

    def save(user_ids):
        rows = [f"22,{known['time']},{user_id},3000,0\n" for user_id in user_ids]
        file.write_text("state,time,entity_id,part_id,stress_z\n" + "".join(rows), encoding="utf8")
        report["sha256"] = {"native.csv": evidence.digest(file)}

    save(reversed(known["selected_user_ids"]))
    assert evidence.check_render(known, report, tmp_path)["matched_point"] == 2
    save([1, *known["selected_user_ids"][1:]])
    with pytest.raises(ValueError, match="user IDs"):
        evidence.check_render(known, report, tmp_path)
    with pytest.raises(ValueError, match="scope"):
        evidence.check_render(known, dict(report, stored_point=1), tmp_path)
