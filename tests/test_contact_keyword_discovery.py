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
from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service
from tests.p06_p09_replay import check_after_d72

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
OBSERVED = EVIDENCE / "a08-contact-keyword-discovery/observations.json"
DATA = json.loads(OBSERVED.read_bytes())
REPLAY = OBSERVED.with_name("replay-d62.json")
CURRENT = json.loads(REPLAY.read_bytes())
D62 = CURRENT["source"]["new"]
CARD_FILE = OBSERVED.with_name("replay-d68.json")
CARDS = json.loads(CARD_FILE.read_bytes())
D68 = CARDS["source"]["new"]
SET_FILE = OBSERVED.with_name("replay-d69.json")
SETS = json.loads(SET_FILE.read_bytes())
D69 = SETS["source"]["new"]
REFERENCE_FILE = OBSERVED.with_name("replay-d69r.json")
REFERENCES = json.loads(REFERENCE_FILE.read_bytes())
D69R = REFERENCES["source"]["new"]
PROPERTY_FILE = OBSERVED.with_name("replay-d72.json")
PROPERTIES = json.loads(PROPERTY_FILE.read_bytes())
D72 = PROPERTIES["source"]["new"]
OPERATIONS_FILE = OBSERVED.with_name("replay-d80.json")
OPERATIONS = json.loads(OPERATIONS_FILE.read_bytes())
D80 = OPERATIONS["source"]["new"]
SEGMENTS_FILE = OBSERVED.with_name("replay-d86.json")
SEGMENTS = json.loads(SEGMENTS_FILE.read_bytes())
D86 = SEGMENTS["source"]["new"]
ENUM_FILE = OBSERVED.with_name("replay-d97.json")
ENUMS = json.loads(ENUM_FILE.read_bytes())
ACTIVE = ENUMS["source"]["new"]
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
    assert D62["head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert D62["snapshot"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert (D62["count"], D62["raw_files"], D62["dirty"]) == (1295, 168, False)
    assert new["route_lf"].keys() == D62["route_lf"].keys()
    assert new["pins_lf"].keys() == D62["pins_lf"].keys()
    assert {p for p, v in new["route_lf"].items() if D62["route_lf"][p] != v} == {
        "src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/automation/recipes.py",
    }
    assert {p for p, v in new["pins_lf"].items() if D62["pins_lf"][p] != v} == {"domain/model/operations.py"}
    assert digest(CARD_FILE.read_bytes()) == "3209385fa38b16692f55628f8b4cff8680716b005e9fca3a6b8b34b252554811"
    assert CARDS["previous_lf"] == digest(REPLAY.read_bytes())
    for key in ("schema", "task", "related", "level", "provenance", "protected"):
        assert CARDS[key] == CURRENT[key]
    assert not any(CARDS[key] for key in ("acceptance_changed", "native_executed", "solver_executed"))
    assert D68["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert D68["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert (D68["count"], D68["raw_files"], D68["dirty"]) == (1333, 168, False)
    assert D62["route_lf"].keys() == D68["route_lf"].keys()
    assert D62["pins_lf"].keys() == D68["pins_lf"].keys()
    assert {p for p, v in D62["route_lf"].items() if D68["route_lf"][p] != v} == {
        "src/ls_prepost_mcp/service.py", "src/ls_prepost_mcp/domain/model/persist.py",
    }
    assert {p for p, v in D62["pins_lf"].items() if D68["pins_lf"][p] != v} == {
        "domain/model/cards.py", "domain/model/operations.py", "domain/model/references.py", "domain/model/schema.py",
    }
    assert digest(SET_FILE.read_bytes()) == "2076687f225871fcf577150ce4c2aa984354f2406f1caa20e5674f636e111b58"
    assert SETS["previous_lf"] == digest(CARD_FILE.read_bytes())
    for key in ("schema", "task", "related", "level", "provenance", "protected"):
        assert SETS[key] == CARDS[key]
    assert not any(SETS[key] for key in ("acceptance_changed", "native_executed", "solver_executed"))
    assert D69["head"] == "ac0032ef9c150d93397ac839c71ffc1e3eca97bd"
    assert D69["snapshot"] == "1e487e37ee5e92e11a436e41ffcedf6373bd71af8962f143fe9b47a6ddb82723"
    assert (D69["count"], D69["raw_files"], D69["dirty"]) == (1344, 168, False)
    assert D68["route_lf"].keys() == D69["route_lf"].keys()
    assert D68["pins_lf"].keys() == D69["pins_lf"].keys()
    assert {p for p, v in D68["route_lf"].items() if D69["route_lf"][p] != v} == {
        "src/ls_prepost_mcp/compact_server.py",
    }
    assert {p for p, v in D68["pins_lf"].items() if D69["pins_lf"][p] != v} == {
        "domain/model/sets.py", "domain/model/operations.py", "domain/model/references.py",
    }
    assert digest(REFERENCE_FILE.read_bytes()) == "c1deaffbf55ea778bd69995b9f137f492f92b1ea8acc01df2fe1ba8cda8ef6c8"
    assert REFERENCES["previous_lf"] == digest(SET_FILE.read_bytes())
    for key in ("schema", "task", "related", "level", "provenance", "protected"):
        assert REFERENCES[key] == SETS[key]
    assert not any(REFERENCES[key] for key in ("acceptance_changed", "native_executed", "solver_executed"))
    assert D69R["head"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert D69R["snapshot"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert (D69R["count"], D69R["raw_files"], D69R["dirty"]) == (1349, 168, False)
    assert D69R["route_lf"] == D69["route_lf"] and D69R["pins_lf"].keys() == D69["pins_lf"].keys()
    assert [p for p, v in D69["pins_lf"].items() if D69R["pins_lf"][p] != v] == ["domain/model/references.py"]
    assert digest(PROPERTY_FILE.read_bytes()) == "d15199a4c0f8238c6816ad3173f77e6ac2e545c5355ee583b9e3818759c5b735"
    assert PROPERTIES["previous_lf"] == digest(SET_FILE.read_bytes())
    assert PROPERTIES["previous_route_lf"] == digest(REFERENCE_FILE.read_bytes())
    for key in ("schema", "task", "related", "level", "provenance", "protected"):
        assert PROPERTIES[key] == REFERENCES[key]
    assert not any(PROPERTIES[key] for key in ("acceptance_changed", "native_executed", "solver_executed"))
    assert D72["head"] == "2d5d432e0bab94fb94d7b771a25aef5d08738874"
    assert D72["snapshot"] == "d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5"
    assert (D72["count"], D72["raw_files"], D72["dirty"]) == (1353, 168, False)
    assert D72["headers"] == D69R["headers"] and D72["pins_lf"] == D69R["pins_lf"]
    assert D72["route_lf"].keys() == D69R["route_lf"].keys()
    assert [p for p, v in D69R["route_lf"].items() if D72["route_lf"][p] != v] == [
        "src/ls_prepost_mcp/model_target_tools.py",
    ]
    note = OBSERVED.with_name("replay-d69-log.json").read_bytes()
    assert digest(note) == "29596b0e20d5682d3c306fdc3a9ebf67de635e246eea7cbe9bec6d4b149b4361"
    fixed = json.loads(note)
    assert fixed["rechecked"] and fixed["previous_lf"] == REFERENCES["previous_lf"]
    assert fixed["inventory"] == D69["inventory"] and fixed["raw_files"] == D69["raw_files"]
    assert D69["log"] == digest(b"") and fixed["log_bytes"] == 18839
    assert len({fixed["log"], D69["log"], D69R["log"], D72["log"]}) == 4
    assert digest(OPERATIONS_FILE.read_bytes()) == "76e58c9a8af70e17973782a63ea0d78608eba6b5901122937895bc3cd634352a"
    assert OPERATIONS["previous_lf"] == digest(PROPERTY_FILE.read_bytes())
    for key in ("schema", "task", "related", "level", "provenance", "protected"):
        assert OPERATIONS[key] == PROPERTIES[key]
    assert not any(OPERATIONS[key] for key in ("acceptance_changed", "native_executed", "solver_executed"))
    assert D80["head"] == "3b497c6068c2c70b976ac9592892546dedab384b"
    assert D80["snapshot"] == "3e04c8da4e7e6fe5f10268387ee2007a600004e847fa8d65664a8868dc4dacf1"
    assert (D80["count"], D80["raw_files"], D80["dirty"]) == (1407, 168, False)
    assert D80["log"] not in {D72["log"], digest(b"")}
    assert D80["inventory"] != D72["inventory"]
    assert D80["route_lf"].keys() == D72["route_lf"].keys()
    assert D80["pins_lf"].keys() == D72["pins_lf"].keys()
    assert {p for p, v in D72["route_lf"].items() if D80["route_lf"][p] != v} == {
        "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/automation/recipes.py",
        "src/ls_prepost_mcp/domain/model/persist.py",
    }
    assert [p for p, v in D72["pins_lf"].items() if D80["pins_lf"][p] != v] == ["domain/model/operations.py"]
    assert digest(SEGMENTS_FILE.read_bytes()) == "8a2fe2bac388bc5f51f0e5beb62c4b689d2c475ae80ad8f9e952f424ce8fbe80"
    assert SEGMENTS["previous_lf"] == digest(OPERATIONS_FILE.read_bytes())
    for key in ("schema", "task", "related", "level", "provenance", "protected"):
        assert SEGMENTS[key] == OPERATIONS[key]
    assert not any(SEGMENTS[key] for key in ("acceptance_changed", "native_executed", "solver_executed"))
    assert D86["head"] == "95f7e356d56f1896468b786e1fdaf83bcbaf603b"
    assert D86["snapshot"] == "b61f3dfbb2c0321bacc78f42577568bffd13661bd5d1119ccbca2e2c19f3bb2d"
    assert (D86["count"], D86["raw_files"], D86["dirty"]) == (1444, 168, False)
    assert D86["log"] not in {D80["log"], digest(b"")}
    assert D86["inventory"] != D80["inventory"]
    assert D86["route_lf"] == D80["route_lf"]
    assert D86["pins_lf"].keys() == D80["pins_lf"].keys()
    assert [p for p, v in D80["pins_lf"].items() if D86["pins_lf"][p] != v] == ["domain/model/operations.py"]
    for path, token in D72["route_lf"].items():
        check_after_d72(path, token)
    for path, token in D86["route_lf"].items():
        if path == SERVICE_NAME:
            check_nonexport_service(ROOT / path, token)
        else:
            assert digest((ROOT / path).read_bytes()) == token, path
    assert digest(ENUM_FILE.read_bytes()) == "09d4a39ee9534fa738f52d0fe7a769755aa1becc307b3349eab6593b413e80a1"
    assert ENUMS["previous_lf"] == digest(SEGMENTS_FILE.read_bytes())
    for key in ("schema", "task", "related", "level", "provenance", "protected"):
        assert ENUMS[key] == SEGMENTS[key]
    assert not any(ENUMS[key] for key in ("acceptance_changed", "native_executed", "solver_executed"))
    assert ACTIVE["head"] == "081ffd6a2a36467ff82427853b5eeefcf9b36db4"
    assert ACTIVE["snapshot"] == "f9f61a82334c974916da6aba0c3342b48f31255bdaac6b4e08daaba1016d1254"
    assert (ACTIVE["count"], ACTIVE["raw_files"], ACTIVE["dirty"]) == (1484, 168, False)
    assert ACTIVE["log"] not in {D86["log"], digest(b"")}
    assert ACTIVE["inventory"] != D86["inventory"]
    assert ACTIVE["route_lf"].keys() == D86["route_lf"].keys()
    assert [p for p, v in D86["route_lf"].items() if ACTIVE["route_lf"][p] != v] == [SERVICE_NAME]
    assert ACTIVE["pins_lf"].keys() == D86["pins_lf"].keys()
    assert [p for p, v in D86["pins_lf"].items() if ACTIVE["pins_lf"][p] != v] == ["domain/model/cards.py"]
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
    for source in (new, D62, D68, D69, D69R, D72, D80, D86, ACTIVE):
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
        segment = D86["headers"][short]
        assert current == dict(segment, reference=current["reference"]) and current != segment
        assert not service.find_recipe(segment["reference"], include_candidates=True)
        superseded = D80["headers"][short]
        assert segment == dict(superseded, reference=segment["reference"]) and segment != superseded
        material = D72["headers"][short]
        assert superseded == dict(material, reference=superseded["reference"])
        assert not service.find_recipe(material["reference"], include_candidates=True)
        assert current["reference"] != superseded["reference"]
        assert current == dict(superseded, reference=current["reference"])
        assert not service.find_recipe(superseded["reference"], include_candidates=True)
        prior = D62["headers"][short]
        cards = D68["headers"][short]
        sets = D69["headers"][short]
        assert sets["keyword"] == current["keyword"] and sets["schema"] == current["schema"]
        assert not service.find_recipe(sets["reference"], include_candidates=True)
        assert len({current["reference"], sets["reference"], cards["reference"], prior["reference"],
                    header["reference"], previous["reference"], material["reference"], superseded["reference"]}) == 8
        assert cards["keyword"] == current["keyword"] and cards["schema"] == current["schema"]
        assert not service.find_recipe(cards["reference"], include_candidates=True)
        assert prior["keyword"] == current["keyword"] and prior["schema"] == current["schema"]
        assert not service.find_recipe(prior["reference"], include_candidates=True)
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
        for source in (old, new, D62, D68, D69, D69R, D72, D80, D86, ACTIVE):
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
    for profile in ("full", "compact"):
        previous = CURRENT["observations"]["new"][profile]
        active = CARDS["observations"]["new"][profile]
        assert previous["calls"] == active["calls"] == 57 and active["created_by_declined"] == 0
        assert active["declined"].keys() == previous["declined"].keys()
        assert len(active["declined"]) == 24
        assert active["created"].keys() == previous["created"].keys()
        for key, item in active["created"].items():
            assert item["model"] == models[key] and item["switches"] == previous["created"][key]["switches"]
            assert re.fullmatch("[0-9a-f]{32}", item["job"]) and item["job"] not in seen
            assert item["manifest"] != previous["created"][key]["manifest"]
            assert item["receipt"] != previous["created"][key]["receipt"]
            seen.add(item["job"])
    assert len(seen) == 42
    for before, after, total in (
        (CARDS, SETS, 56), (SETS, REFERENCES, 70), (REFERENCES, PROPERTIES, 84), (PROPERTIES, OPERATIONS, 98),
        (OPERATIONS, SEGMENTS, 112), (SEGMENTS, ENUMS, 126),
    ):
        for profile in ("full", "compact"):
            previous = before["observations"]["new"][profile]
            active = after["observations"]["new"][profile]
            assert previous["calls"] == active["calls"] == 57 and active["created_by_declined"] == 0
            assert active["declined"].keys() == previous["declined"].keys()
            assert len(active["declined"]) == 24
            assert active["created"].keys() == previous["created"].keys()
            for key, item in active["created"].items():
                assert item["model"] == models[key] and item["switches"] == previous["created"][key]["switches"]
                assert re.fullmatch("[0-9a-f]{32}", item["job"]) and item["job"] not in seen
                assert item["manifest"] != previous["created"][key]["manifest"]
                assert item["receipt"] != previous["created"][key]["receipt"]
                seen.add(item["job"])
        assert len(seen) == total


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_expired_pins_and_invalid_switches_then_successful_mixed_switches(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")
    source = tmp_path / "input.k"
    source.write_bytes(fixture())
    params = dict(units="mm-ms-kg", a=dict(part=2), b=dict(part=1), params=dict(fs=.15))

    async def probe():
        async with connect(tmp_path, profile) as session:
            historical = [*DATA["source"].values(), D62, D68, D69, D69R, D72, D80, D86]
            for prior in [row for source in historical for row in source["headers"].values()]:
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
