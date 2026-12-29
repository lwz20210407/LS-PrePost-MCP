"""D72 native inputs bypass both later ASCII MATSUM fixes. No other edit is admitted."""
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BEFORE = "2d5d432e0bab94fb94d7b771a25aef5d08738874"
AFTER = "ba182e30b012c56ef535c30b470acdff5d34b6f4"
MODULE = "src/ls_prepost_mcp/domain/results/energy_readers.py"
TOOL = "src/ls_prepost_mcp/energy_tools.py"
MEASURED = "19b44033320b16c0619cdd2f4e996d09c7761f671ea17ad0c3bc87d8aa721dde"
CURRENT = "7a4a54754df30ec3e0c73abf61bf445b626efb7b2f00555f15955e130eb845f6"
DISPATCH = "aced8022cce584c70b31d29ce66b079293f6eb5e0f25e5f47a6ab7c737ee19ad"


TIME_FIX = "a6dde2a55e0040b92b77af25596cbc47468134ff"
TIME_SHA = "b61504ba1879617e8343aa6133be6ce32ad39dfa8af14f7793d859adcd626ddc"


D77 = "9b0884447e32078a2b9ca6ec9fec9773be445b4c"
NUMERIC_MODULES = {
    "domain/results/energy.py": "e55a0a4d1572d8c60061b5a484d982ff9e652729ed580631069efdfcfee73f85",
    "domain/results/energy_readers.py": "4c759076710706c89949e17d460a8f233e9065cdf8ec0b9551f92b493735db21",
}


def verify_d77(data):
    assert data["head"] == D77
    assert data["tree"] == "2c72f8fce4ffe1ffd3d09eeeb0846fe4b4f62fc1"
    assert data["snapshot"] == "425934716f2424db0031de24dab1e3cb6ba0719822e832cf8f3baf611fa3a3bc"


def _verify_time_delta(original: str, current: str):
    changes = (
        ("MAX_RECORD_CHARS = 16_384\n",
         "# An unsupported MATSUM time delimiter must not silently reuse the last time.\n"
         r'MALFORMED_TIME = re.compile(r"\s*time\s*(?:[,:;]|\.+(?!\.))\s*(?:[+\-.\d]|\S+\s*$|$)", re.I)' "\n"),
        ("        # A header starts a new part even if the marker or ID is damaged.\n",
         """        if time is not None and MALFORMED_TIME.match(line):
            raise EnergyBalanceError("Malformed MATSUM time record: expected '='")
"""),
    )
    for marker, insertion in changes:
        assert original.count(marker) == 1
        original = original.replace(marker, insertion + marker)
    assert original == current


def verify_d75(data):
    assert data["head"] == TIME_FIX
    assert data["tree"] == "be2ab9229f102e3fc7f9c220a7ad6f9c835c8a5b"
    assert data["snapshot"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"


def _verify_matsum_delta(original: str, current: str):
    # Reproduce the four exact edits. Keep every other line of all readers intact.
    changes = (
        (r'MATERIAL = re.compile(r"mat\.\s*#\s*=\s*([+-]?\d+)", re.I)',
         r'MATERIAL_START = re.compile(r"\s*mat\s*(?:\.\s*)?[#=]", re.I)' "\n"
         r'MATERIAL = re.compile(r"\s*mat\.\s*#\s*=\s*([+-]?\d+)(?=\s|$)", re.I)'),
        ("""        # Even a broken standalone header must end attribution to the previous part.
        if time is not None and first_name == "mat.#" and not rest.startswith("="):
            issue("Malformed MATSUM part identifier: missing assignment '='")
""", ""),
        ("        strict_record(line)\n",
         """        # A header starts a new part even if the marker or ID is damaged.
        # Q06 keeps collecting diagnostics, so detach before reading any continuation.
        mat = MATERIAL.match(line)
        if time is not None and MATERIAL_START.match(line):
            current = None
            if not mat:
                issue("Malformed MATSUM part identifier")
                continue
        strict_record(line)
"""),
        ("        mat = MATERIAL.search(line)\n", ""),
    )
    for marker, replacement in changes:
        assert original.count(marker) == 1
        original = original.replace(marker, replacement)
    assert original == current


def _verify_native_request(row, kind):
    if kind == "ascii":
        assert row["branch"]["entity_ids"] == []
        assert row["returncode"] == 0 and row["graphics"] is False
        assert row["branch"]["samples"] == row["samples"]
    else:
        assert kind == "binout"
        params = row["parameters"]
        assert params["native_check"] is True and params["input_format"] == "binout"
        assert params["include_parts"] is True and params.get("matsum_path") is None
        assert set(row["native"]["branches"]) == {"glstat", "matsum"}


def assert_native_energy_reader(path: Path, expected: str, archive: dict, kind: str):
    """Only the retained GLSTAT-only ASCII and binary GLSTAT/MATSUM comparisons."""
    assert path == ROOT / MODULE and path.resolve(strict=True) == path and expected == MEASURED
    assert archive["head"] == BEFORE and archive["modules_sha256_lf"].get(
        MODULE, archive["modules_sha256_lf"].get("domain/results/energy_readers.py")) == MEASURED
    assert kind in ("ascii", "binout") and len(archive["runs"]) == (15 if kind == "ascii" else 20)
    for row in archive["runs"]:
        _verify_native_request(row, kind)

    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT, timeout=30)

    assert git("diff", "--name-only", BEFORE, AFTER, "--", "src").decode().splitlines() == [MODULE]
    original = git("show", BEFORE + ":" + MODULE)
    current = git("show", AFTER + ":" + MODULE)
    assert hashlib.sha256(original).hexdigest() == MEASURED
    assert hashlib.sha256(current).hexdigest() == CURRENT
    fixed = git("show", TIME_FIX + ":" + MODULE)
    assert hashlib.sha256(fixed).hexdigest() == TIME_SHA
    _verify_time_delta(current.decode(), fixed.decode())
    # Compare both numerical modules with D77, retaining the older offline
    # parser proofs. Each native archive is verified in its own test.
    for name, checksum in NUMERIC_MODULES.items():
        current_path = ROOT / "src/ls_prepost_mcp" / name
        file = current_path.relative_to(ROOT).as_posix()
        measured = git("show", D77 + ":" + file)
        assert hashlib.sha256(measured).hexdigest() == checksum
        assert measured == current_path.read_bytes().replace(b"\r\n", b"\n")
        if name == "domain/results/energy.py":
            prior = git("show", BEFORE + ":" + file)
            old = archive["modules_sha256_lf"]
            assert hashlib.sha256(prior).hexdigest() == old.get(file, old.get(name))
            assert prior == git("show", TIME_FIX + ":" + file)
        else:
            assert current_path == path and fixed == git("show", D77 + "^:" + file)
    _verify_matsum_delta(original.decode(), current.decode())
    # This exact dispatch rejects include_parts=True for a direct native ASCII check.
    dispatch = git("show", BEFORE + ":" + TOOL)
    assert hashlib.sha256(dispatch).hexdigest() == DISPATCH
    assert dispatch == (ROOT / TOOL).read_bytes().replace(b"\r\n", b"\n")

    evidence = ROOT / "docs/decisions/evidence/q12-review-round5"
    body = (evidence / f"{kind}-offline-d73.json").read_bytes().replace(b"\r\n", b"\n")
    stamps = {
        "ascii": "f219aa2346606c1d731f733061aa8bffa641de525c0e828d3a02d71b9ae4472a",
        "binout": "bd81617a6b63c5a8cda583e5777684d474e2c39c4acaa6030b3126dbd99a5e57",
    }
    assert hashlib.sha256(body).hexdigest() == stamps[kind]
    proof = json.loads(body)
    assert proof["native_executed"] is False and proof["archive"] == BEFORE
    assert proof["source"]["head"] == AFTER and proof["source"]["tree"] == "8de3022db51e3a2f284f25aa7a69631fb86cc5f7"
    assert proof["source"]["snapshot"] == "ca2a1cb4751a29c6a445f87741d628ccd6113d9221e9f440872cb59fdddec40a"
    assert set(proof["runs"]) == {kind}
    body75 = (evidence / "offline-d75.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(body75).hexdigest() == "dd93a8087487b4c609700b11182583e60c90f2f6704ba532852460fcf45daa72"
    fresh = json.loads(body75)
    verify_d75(fresh["source"])
    assert fresh["native_executed"] is False and fresh["archive"] == BEFORE
    assert set(fresh["runs"]) == {"ascii", "binout"} and fresh["runs"][kind] == proof["runs"][kind]
    lookup = {r["host"]: r for r in proof["runs"][kind]}
    assert len(lookup) == len(proof["runs"][kind]) == len(archive["runs"])
    for row in archive["runs"]:
        result = lookup[row["host_job"] if kind == "ascii" else row["job"]]
        assert row["profile"] == result["profile"] and row["case"] == result["case"]
        if kind == "ascii":
            assert result["child"] == row["child"] and result["version"] == row["version"]
            assert result["samples"] == row["samples"] and result["curves"] == len(row["branch"]["components"])
            assert result["program_sha256"] == row["program_sha256"]
            assert result["commands_sha256"] == row["command_sha256"]
            assert result["part_rows"] == 0 and result["files"] == {"energy_balance.csv": row["host_csv"]}
        else:
            job, = row["native"]["jobs"]
            assert result["child"] == job["job_id"] and result["version"] == row["native"]["file_version"]
            assert result["samples"] == job["samples"] and result["curves"] == job["series"]
            assert result["program_sha256"] == job["script_sha256"]["energy.scl"]
            assert result["commands_sha256"] == job["script_sha256"]["commands.cfile"]
            assert result["part_rows"] == row["series"]["part_rows"]
            assert result["files"] == {k: v for k, v in row["artifacts"].items() if k.endswith(".csv")}
