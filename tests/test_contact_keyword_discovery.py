"""Verify the five keyword-only candidate pins and independent host contact readback."""
import asyncio
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
OBSERVED = EVIDENCE / "a08-contact-keyword-discovery/observations.json"
DATA = json.loads(OBSERVED.read_bytes())
REPLAY = OBSERVED.with_name("replay-d62.json")
CURRENT = json.loads(REPLAY.read_bytes())
ACTIVE = CURRENT["source"]["new"]
REOPEN = EVIDENCE / "p06-contact-creation"
NATIVE = json.loads((REOPEN / "reopen.json").read_bytes())
FLAGS = ("isym", "erosop", "iadj")


def digest(body):
    return hashlib.sha256(body.replace(b"\r\n", b"\n")).hexdigest()


def canonical(obj):
    return digest(json.dumps(obj, sort_keys=True).encode())


def test_registered_contact_recipes_bind_the_measured_keyword_sources():
    assert digest(OBSERVED.read_bytes()) == "43d0263875b2b3b60202c5761522fb9476242432b1e3d0cd13fd5d7130a16244"
    assert (DATA["task"], DATA["related"], DATA["level"]) == ("A08", "P06", "L1")
    assert not (DATA["acceptance_changed"] or DATA["native_executed"] or DATA["solver_executed"])
    old, new = DATA["source"]["old"], DATA["source"]["new"]
    assert old["head"] == "648be4db083f78f8b7304190093100e4593787ae"
    assert new["head"] == "30f363f00baa08c38dd398f96190c5188e34c8d3"
    assert old["count"] == 1286 and new["count"] == 1287 and not (old["dirty"] or new["dirty"])
    assert (old["raw_files"], new["raw_files"]) == (26, 138)
    assert old["route_lf"] == new["route_lf"] and len(new["route_lf"]) == 10
    assert old["pins_lf"].keys() == new["pins_lf"].keys() and len(new["pins_lf"]) == 10
    assert [p for p, v in old["pins_lf"].items() if new["pins_lf"][p] != v] == ["automation/contact_recipes.py"]
    assert digest(REPLAY.read_bytes()) == "a475bae9c97291f21cc85b1acaafb65910885312a86df8e60d1028386728cef8"
    assert CURRENT["previous_lf"] == digest(OBSERVED.read_bytes())
    assert (CURRENT["task"], CURRENT["related"], CURRENT["level"]) == ("A08", "P06", "L1")
    assert not any(CURRENT[key] for key in ("acceptance_changed", "native_executed", "solver_executed"))
    assert ACTIVE["head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert ACTIVE["snapshot"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert (ACTIVE["count"], ACTIVE["raw_files"], ACTIVE["dirty"]) == (1295, 168, False)
    assert new["route_lf"].keys() == ACTIVE["route_lf"].keys()
    assert new["pins_lf"].keys() == ACTIVE["pins_lf"].keys()
    assert {p for p, v in new["route_lf"].items() if ACTIVE["route_lf"][p] != v} == {
        "src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/automation/recipes.py",
    }
    assert {p for p, v in new["pins_lf"].items() if ACTIVE["pins_lf"][p] != v} == {"domain/model/operations.py"}
    for path, token in ACTIVE["route_lf"].items():
        assert digest((ROOT / path).read_bytes()) == token, path
    for path, token in ACTIVE["pins_lf"].items():
        assert digest((ROOT / "src/ls_prepost_mcp" / path).read_bytes()) == token, path
    assert CURRENT["provenance"] == DATA["provenance"] and CURRENT["protected"] == DATA["protected"]
    assert DATA["provenance"] == {name: digest((REOPEN / name).read_bytes()) for name in ("evidence.json", "reopen.json")}


def test_historical_candidate_code_is_available_at_each_measured_revision():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=40)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Historical candidate definitions require full Git history")
    for source in DATA["source"].values():
        path = "src/ls_prepost_mcp/automation/contact_recipes.py"
        assert digest(git("show", source["head"] + ":" + path)) == source["pins_lf"]["automation/contact_recipes.py"]
    old, new = DATA["source"]["old"], DATA["source"]["new"]
    assert git("diff", "--name-only", old["head"], new["head"], "--", "src", "examples").decode().splitlines() == [path]
    for source in (new, ACTIVE):
        paths = dict(source["route_lf"])
        paths.update({"src/ls_prepost_mcp/" + p: v for p, v in source["pins_lf"].items()})
        data = subprocess.check_output(
            ["git", "cat-file", "--batch"], cwd=ROOT, timeout=40,
            input="".join(f"{source['head']}:{p}\n" for p in paths).encode(),
        )
        for name, token in paths.items():
            heading, data = data.split(b"\n", 1)
            _, kind, size = heading.split()
            assert kind == b"blob"
            end = int(size)
            assert digest(data[:end]) == token and data[end:end + 1] == b"\n", name
            data = data[end+1:]
        assert not data


def test_only_erosion_schema_changed_and_all_five_exact_references_rotated(tmp_path):
    service = Service(Settings(tmp_path))
    catalog = service.find_recipe(task_id="P06", channel="keyword", include_candidates=True)
    rows = {row["id"]: row for row in catalog}
    assert len(rows) == len(catalog) == len(NATIVE["cases"]) == 5
    old, new = DATA["source"]["old"], DATA["source"]["new"]
    assert old["headers"].keys() == new["headers"].keys() == NATIVE["cases"].keys()
    for short, header in new["headers"].items():
        previous = old["headers"][short]
        name = header["reference"].split("@")[0]
        row = rows[name]
        current = ACTIVE["headers"][short]
        assert row["reference"] == current["reference"]
        assert len({current["reference"], header["reference"], previous["reference"]}) == 3
        assert current["keyword"] == header["keyword"] and current["schema"] == header["schema"]
        assert row["keyword"] == header["keyword"] == previous["keyword"]
        assert row["source_sha256_lf"] == ACTIVE["pins_lf"]
        assert row["tier"] == "candidate" and row["verification_level"] == "L1"
        assert not row["native_executed"] and not row["versions_verified"]
        assert service.find_recipe(row["reference"], include_candidates=True) == [row]
        assert not service.find_recipe(previous["reference"], include_candidates=True)
        assert not service.find_recipe(header["reference"], include_candidates=True)
        for query in (name.removeprefix("contact:"), row["keyword"]):
            assert not service.find_recipe(query)
            assert service.find_recipe(query, include_candidates=True) == [row]
        assert (previous["schema"] != header["schema"]) == (short == "eroding")
        for source in (old, new, ACTIVE):
            # The earlier erosion candidate used the sliding schema, excluding all three switches.
            use_sliding = source is old and short == "eroding"
            params = rows["contact:automatic_surface_to_surface"]["parameters"] if use_sliding else row["parameters"]
            assert source["headers"][short]["schema"] == canonical(params)
            token = canonical([name, params, row["keyword"], source["pins_lf"]])
            assert source["headers"][short]["reference"] == name + "@" + token
    schema = rows["contact:eroding_surface_to_surface"]["parameters"]
    assert schema["properties"]["params"] == {"$ref": "#/$defs/ErosionOptions"}
    options = schema["$defs"]["ErosionOptions"]
    assert not options["additionalProperties"] and options["required"] == ["fs"]
    for key in FLAGS:
        assert options["properties"][key] == dict(type="integer", minimum=0, maximum=1, title=key.capitalize())


def test_rejections_and_generated_inputs_agree_with_archived_five_build_reopen_bytes():
    assert {entry["version"] for entry in NATIVE["observations"]} == {"410", "411", "412", "413", "414"}
    assert DATA["protected"]["input.k"] == hashlib.sha256(fixture()).hexdigest()
    seen = set()
    models = {}
    for profile in ("full", "compact"):
        earlier, active = [DATA["observations"][key][profile] for key in ("old", "new")]
        assert earlier["calls"] == 7 and not earlier["created"] and set(earlier["declined"]) == {"erosion-extra"}
        assert active["calls"] == 42 and earlier["created_by_declined"] == active["created_by_declined"] == 0
        expected = {"stale-" + short for short in NATIVE["cases"]} | {"cross-family"}
        expected.update(f"invalid-{key}-{pos}" for key in FLAGS for pos in range(6))
        assert set(active["declined"]) == expected and len(expected) == 24
        assert set(active["created"]) == {"mixed-101", "mixed-010"} | {"create-" + k for k in NATIVE["cases"]}
        for name, item in active["created"].items():
            assert re.fullmatch("[0-9a-f]{32}", item["job"]) and item["job"] not in seen
            seen.add(item["job"])
            assert models.setdefault(name, item["model"]) == item["model"]
            if name.startswith("mixed-"):
                assert item["switches"] == [int(x) for x in name.removeprefix("mixed-")]
                continue
            short = name.removeprefix("create-")
            assert item["switches"] == ([None, 1, None] if short == "eroding" else None)
            assert all(run["cases"][short]["model"] == item["model"] for run in NATIVE["observations"])
    assert len(seen) == 14 and len(set(models.values())) == 7
    for profile in ("full", "compact"):
        previous = DATA["observations"]["new"][profile]
        active = CURRENT["observations"]["new"][profile]
        # New capture also queried each bare name twice and its keyword once.
        assert active["calls"] == previous["calls"] + 3 * len(NATIVE["cases"]) == 57
        assert active["created_by_declined"] == 0
        assert active["declined"].keys() == previous["declined"].keys()
        assert active["created"].keys() == previous["created"].keys()
        for key, item in active["created"].items():
            assert item["model"] == previous["created"][key]["model"] == models[key]
            assert item["switches"] == previous["created"][key]["switches"]
            assert re.fullmatch("[0-9a-f]{32}", item["job"]) and item["job"] not in seen
            seen.add(item["job"])
    assert len(seen) == 28


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_expired_pins_and_invalid_switches_then_successful_mixed_switches(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")
    source = tmp_path / "input.k"
    source.write_bytes(fixture())
    params = dict(units="mm-ms-kg", a=dict(part=2), b=dict(part=1), params=dict(fs=.15))

    async def probe():
        async with connect(tmp_path, profile) as session:
            for prior in [row for source in DATA["source"].values() for row in source["headers"].values()]:
                with pytest.raises(ValueError, match="current pinned contact reference"):
                    await call(session, profile, "run_recipe", recipe=prior["reference"],
                               parameters=params, model=str(source))
            row, = await call(session, profile, "find_recipe", query="contact:eroding_surface_to_surface",
                              include_candidates=True)
            assert row["reference"] == ACTIVE["headers"]["eroding"]["reference"]

            async def create(**flags):
                request = dict(params, params=dict(fs=.15, **flags))
                return await call(session, profile, "run_recipe", recipe=row["reference"],
                                  model=str(source), parameters=request)

            for flag in FLAGS:
                for bad in (-1, 2, 1., "1", True, None):
                    with pytest.raises(ValueError, match="non-null" if bad is None else "params\\." + flag):
                        await create(**{flag: bad})
            assert not list((tmp_path / "jobs").glob("*"))
            for bits in ((1, 0, 1), (0, 1, 0)):
                reply = await create(**dict(zip(FLAGS, bits, strict=True)))
                assert reply["status"] == "succeeded" and reply["data"]["recipe"]["native_executed"] is False
                path = Path(reply["data"]["main"])
                assert path.is_relative_to(tmp_path / "jobs" / reply["job_id"])
                lines = path.read_bytes().splitlines()
                index, = [i for i, line in enumerate(lines) if line.split() == [b"$#", b"isym", b"erosop", b"iadj"]]
                assert lines[index + 1] == "".join(f"{bit:10d}" for bit in bits).encode()
                assert source.read_bytes() == fixture()

    asyncio.run(probe())
