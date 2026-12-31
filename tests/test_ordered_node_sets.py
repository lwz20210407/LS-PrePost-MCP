"""Contrast retained ADD syntax with a first-seen NODE LIST on one pinned, owned model."""

import asyncio
import json
from pathlib import Path

import pytest

from examples.workflows import include_impact
from examples.workflows import ordered_node_sets as flow
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, node_sets
from ls_prepost_mcp.native.versions import require_installation
from ls_prepost_mcp.service import Service
from tools import verify_node_set_user_ids as fixture

OUTPUT = "node-set-identities.json"
COUNTS = {"nodes": 4, "elements": 0}


def inspect(path, kind):
    deck = KeywordDeck.load(path)
    assert not deck.warnings and not deck.includes and not deck.references(True).dangling()
    sets = node_sets.NodeSets(deck)
    assert set(sets.blocks) == {101, 202, 303}
    assert sets.definition(101).operands == (121, 37)
    assert sets.definition(202).ranges == ((0, 100, 1),)
    row = sets.definition(303)
    assert row.kind == kind
    assert row.operands == ((101, 202) if kind == node_sets.ADD else (121, 37, 11, 89))
    assert node_sets.resolve_many(deck, [101, 202, 303]) == fixture.EXPECTED


@pytest.fixture
def operands(tmp_path):
    model = tmp_path / "source.k"
    model.write_bytes(fixture.SOURCE.encode("ascii"))
    result = Service(Settings(tmp_path)).create_entities(str(model), fixture.OPERATIONS[:2])
    assert result["status"] == "succeeded"
    return Path(result["data"]["main"])


@pytest.mark.parametrize(("sid", "operands"), [
    (False, [101]), (303., [101]), (303, [101., 202]), (303, [True]), (303, []), (303, [101, 101]),
    (303, "101"), (202, [101]), (303, [101, 303]), (303, [999]), (303, list(range(1, 102))),
])
def test_invalid_or_unknown_operands_fail_without_edits(tmp_path, sid, operands):
    source = tmp_path / "source.k"
    source.write_bytes(fixture.SOURCE.encode("ascii"))
    with pytest.raises((ValueError, KeyError)):
        flow.prepare(source, sid, operands)
    assert source.read_bytes() == fixture.SOURCE.encode("ascii") and list(tmp_path.iterdir()) == [source]


def test_first_seen_order_and_limit(operands, monkeypatch):
    assert flow.prepare(operands, 303, [101, 202])["ids"] == [121, 37, 11, 89]
    assert flow.prepare(operands, 303, [202, 101])["ids"] == [11, 37, 89, 121]
    with pytest.raises(ValueError, match="already exists"):
        flow.prepare(operands, 202, [101])
    monkeypatch.setattr(flow, "MAX_MEMBERS", 4)
    with pytest.raises(ValueError, match="limit"):
        flow.prepare(operands, 303, [101, 202])


def test_list_snapshot_does_not_replace_the_input(operands, tmp_path):
    output = tmp_path / "snapshot"
    before = operands.read_bytes()
    row = asyncio.run(flow.run(model=operands, output=output, sid=303, set_ids=[101, 202]))
    assert not row["native"] and row["storage"] == "LIST" and not row["updates_with_operands"]
    assert row["sid"] == 303 and row["set_ids"] == [101, 202] and row["member_count"] == 4
    assert operands.read_bytes() == before and digest(operands) == row["input_sha256"]
    assert digest(output / row["main"]) == row["sha256"] != digest(operands)
    inspect(output / row["main"], "list")


async def prepare(session, profile):
    outputs = [dict(name=OUTPUT, kind="json")]
    job = await flow.call(session, profile, "prepare_native_program", language="python", code=fixture.PROGRAM,
                          outputs=outputs, expected_counts=COUNTS)
    data = job["data"]
    assert job["status"] == "prepared" and job["action"] == "prepare_native_program"
    assert data["language"] == "python" and data["rendered_source"] == fixture.PROGRAM
    assert data["expected_counts"] == COUNTS and data["outputs"] == outputs and not data["dependencies"]
    return job


async def observe(service, session, profile, program, path):
    token = program["data"]["sha256"]
    before = digest(path)
    result = await flow.call(session, profile, "execute_native_program", prepared_job_id=program["job_id"],
                             expected_sha256=token, model=str(path), file_type="keyword", graphics=False, launch_mode="c")
    assert result["status"] == "succeeded" and result["action"] == "execute_native_program", result.get("error")
    assert result["data"]["bundle_sha256"] == token and result["data"]["declared_contract_verified"]
    assert all(result["data"]["counts"][k] == n for k, n in COUNTS.items())
    folder = service.jobs.root / result["job_id"]
    assert before == digest(path) == digest(folder / "input_data")
    assert Path(result["inputs"][0]["path"]) == path and result["inputs"][0]["sha256"] == before
    artifact, = result["artifacts"]
    output = folder / OUTPUT
    assert artifact["validated"] and artifact["kind"] == "json" and Path(artifact["path"]) == output
    assert artifact["sha256"] == digest(output) and artifact["size"] == output.stat().st_size
    check = fixture.validate(json.loads(output.read_bytes()))
    return dict(job_id=result["job_id"], input_sha256=before, raw_sha256=digest(output),
                mapping=check["mapping"], sets=check["sets"])


async def reopen(service, session, profile, path):
    tree = service.settings.native_keyword_report(path)
    assert len(tree["files"]) == 1 and not tree["reference_count"]
    row = dict(root=path.name, tree_sha256=tree["tree_sha256"], reference_count=0, file_count=1)
    result = JobResult.model_validate(await flow.call(session, profile, "save_model", model=str(path),
                                                       expected_counts=COUNTS, expected_part_ids=[]))
    assert result.operation == "save_model" and service.jobs.get(result.job_id)["result"] == result.model_dump(mode="json")
    proof = include_impact._verify(service, path, result, row)
    saved = Path(result.data["main"])
    assert saved != path and saved.read_bytes() == path.read_bytes() and proof["raw_reopen"]
    assert not proof["part_ids"] and all(proof["counts"][k] == n for k, n in COUNTS.items())
    return saved, proof


def check_order(observation, ordered):
    rows = {s["sid"]: s for s in observation["sets"]}
    assert set(rows) == {101, 202, 303} and all(s["membership_equal"] for s in rows.values())
    assert rows[101]["definition_order_equal"] and rows[202]["definition_order_equal"]
    assert rows[303]["definition_order_equal"] is ordered
    assert rows[303]["native_user_ids"] == ([121, 37, 11, 89] if ordered else [11, 37, 89, 121])


async def compare(root, exe=None):
    profile = "full"
    work = root / "work"
    work.mkdir()
    source = work / "source.k"
    original = fixture.SOURCE.encode("ascii")
    source.write_bytes(original)
    service = Service(Settings(work))
    jobs = []
    async with flow.connect(work, profile, exe) as session:
        operands, seed = await flow.create(session, profile, work, source, fixture.OPERATIONS[:2])
        add, add_result = await flow.create(session, profile, work, operands, fixture.OPERATIONS[2:])
        snapshot, list_result = await flow.materialize(session, profile, work, operands, 303, [101, 202])
        assert len({seed["job_id"], add_result["job_id"], list_result["job_id"]}) == 3
        program = await prepare(session, profile)
        report = dict(profile=profile, native=bool(exe), operands=seed, source_sha256=digest(source),
                      program=program["job_id"], bundle=program["data"]["sha256"], cases={})
        for kind, model, edit in [(node_sets.ADD, add, add_result), ("list", snapshot, list_result)]:
            inspect(model, kind)
            report["cases"][kind] = dict(edit=edit)
            if exe:
                before = await observe(service, session, profile, program, model)
                saved, proof = await reopen(service, session, profile, model)
                inspect(saved, kind)
                after = await observe(service, session, profile, program, saved)
                assert before["input_sha256"] == after["input_sha256"] == edit["sha256"]
                assert before["mapping"] == after["mapping"] and before["sets"] == after["sets"]
                for observation in (before, after):
                    check_order(observation, kind == "list")
                report["cases"][kind].update(before=before, save=proof, after=after)
                jobs.extend([before["job_id"], *proof["native_jobs"], after["job_id"]])
    assert source.read_bytes() == original and digest(operands) == seed["sha256"] == list_result["input_sha256"]
    assert digest(add) == add_result["sha256"] != list_result["sha256"] == digest(snapshot)
    if exe:
        assert len(set(jobs)) == len(jobs) == 8
        assert digest(exe) == fixture.VERIFIED_BINARY_SHA256
        report.update(binary_sha256=digest(exe), jobs=jobs)
        for job_id in jobs:
            process = service.jobs.get(job_id)["process"]
            assert Path(process["argv"][0]).resolve(strict=True) == exe and "-nographics" in process["argv"]
            assert process["graphics"] is process["timed_out"] is process["configuration"]["source_modified"] is False
            assert process["returncode"] == 0
    with (root / "comparison.json").open("x", encoding="utf8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)


def test_pair_prepares_same_exact_native_id_reader(tmp_path):
    asyncio.run(compare(tmp_path))
    row = json.loads((tmp_path / "comparison.json").read_bytes())
    assert not row["native"] and set(row["cases"]) == {node_sets.ADD, "list"}


@pytest.mark.native
def test_pinned_node_set_order_roundtrip(pytestconfig):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Use --run-native on the pinned 4.13 binary")
    path = pytestconfig.getoption("--native-executable")
    if not path:
        unavailable = pytest.fail if pytestconfig.getoption("--native-strict") else pytest.skip
        unavailable("Provide --native-executable")
    if digest(Path(path)) != fixture.VERIFIED_BINARY_SHA256:
        pytest.skip("The owned fixture's native ID mapping applies only to a pinned 4.13 executable")
    exe = Path(path).resolve(strict=True)
    version = require_installation(exe, version="4.13")
    assert version["version_source"] == "file_version_resource" and not version["resource_conflict"]
    root = pytestconfig._native_root / "p04-node-order"
    root.mkdir()
    asyncio.run(compare(root, exe))
