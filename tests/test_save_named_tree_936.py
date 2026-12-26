"""Strict offline checks of the CP936 named-master client. No native process is created."""

import json
from pathlib import Path

import pytest

from examples.workflows import save_named_tree_936 as client
from ls_prepost_mcp.core.contracts import CheckResult, JobResult

NAME = "气囊 装配.k"
PLAIN = {"counts": {"nodes": 6, "elements": 1, "states": 1}, "part_ids": [91]}
BAG = {**PLAIN, "mesh_digest": {k: "a" * 64 for k in client.GEOMETRY_KEYS}}


def _write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def _record(root, version="4.13.0.1"):
    main = root / "named" / NAME
    main.parent.mkdir()
    main.write_bytes(b"*KEYWORD\n*NODE\n3,1,2,3\n*END\n")
    job = root / "observed"
    job.mkdir()
    _write(job / "response.json", {"job_id": job.name, "ok": True, "data": BAG})
    for when in ["before.json", "after.json"]:
        _write(job / when, {"cwd": str(main.parent), "path": str(main)})
    cmd = ('open keyword "' + NAME + '"\r\n').encode("cp936")
    banner = b"$# LS-PrePost command file created by LS-PrePost(R) " + client._BANNERS[version] + b" -64bit-Window\r\n"
    (job / "commands.cfile").write_bytes(cmd)
    (job / "lspost.cfile").write_bytes(banner + cmd)
    if version == "4.13.0.1":
        events = b"start of reading file " + cmd[13:] + b"end of read file " + cmd[13:]
    else:
        events = b" Time to read keyword file =  0.057 seconds\r\n Time to process element data =  0.012 seconds\r\n"
    (job / "lspost.msg").write_bytes(b'new\r\nrunpython "enter.py"\r\n' + cmd + events + b"Finished reading model\r\n"
                                     + client.nc.run_script(job / "bootstrap.py").encode("ascii") + b"\r\n")
    return job, main


def test_command_and_response_require_all_four_fingerprints(tmp_path):
    job, main = _record(tmp_path)
    assert client._verify_response(job, main, BAG, True, "4.13.0.1") == BAG
    for key in client.GEOMETRY_KEYS:
        bad = {**BAG, "mesh_digest": {**BAG["mesh_digest"], key: "b" * 64}}
        with pytest.raises(ValueError, match="fingerprints"):
            client._verify_response(job, main, bad, True, "4.13.0.1")
    with pytest.raises(ValueError):
        client._inventory({**BAG, "mesh_digest": {}}, True)


@pytest.mark.parametrize("bad", ["ascii.k", "🚗.k", "bad/名.k", "中;文.k"])
def test_use_only_round_trippable_cp936_names(bad):
    with pytest.raises(ValueError):
        client._payload(bad)


def test_generated_scripts_do_not_change_host_directory_or_inject_an_alias(tmp_path):
    cwd = Path.cwd()
    job = tmp_path / "job"
    job.mkdir()
    main = tmp_path / "named" / NAME
    if not str(job).isascii():
        with pytest.raises(ValueError, match="ASCII"):
            client._scripts(job, main, True)
        return
    script = client._scripts(job, main, True)
    assert Path.cwd() == cwd
    command = script.read_bytes().splitlines()
    assert command[2] == ('open keyword "' + NAME + '"').encode("cp936")
    assert command[1] == b'runpython "enter.py"' and command[3].startswith(b'runpython "')
    assert NAME.encode("utf-8") not in script.read_bytes()
    request = json.loads((job / "request.json").read_text(encoding="utf-8"))
    assert "model" not in request and request["parameters"] == {"verify_transformed_mesh": True}
    for path in [job / "enter.py", job / "bootstrap.py"]:
        compile(path.read_text(encoding="ascii"), str(path), "exec")


@pytest.mark.parametrize("bad", ["wrong_dir", "alias", "utf8", "twice", "warning", "missing", "no_read", "failed",
                                  "success_with_error", "other_job", "other_id", "bad_counts", "no_command"])
def test_failed_or_mismatched_evidence_cannot_certify_an_open(tmp_path, bad):
    job, main = _record(tmp_path)
    cmd = job / "lspost.cfile"
    msg = job / "lspost.msg"
    response = job / "response.json"
    fields = json.loads(response.read_text(encoding="utf-8"))
    if bad == "wrong_dir":
        _write(job / "before.json", {"cwd": str(tmp_path), "path": str(main)})
    if bad == "alias":
        cmd.write_bytes(b'open keyword "airbag.k"\n')
    if bad == "utf8":
        cmd.write_bytes(cmd.read_bytes().decode("cp936").encode())
    if bad == "twice":
        cmd.write_bytes(cmd.read_bytes() * 2)
    if bad == "warning":
        msg.write_bytes(msg.read_bytes() + b"Warning: missing model data\n")
    if bad == "missing":
        msg.write_bytes(msg.read_bytes() + b"The file cannot open or does not exist!\n")
    if bad == "no_read":
        msg.write_bytes(cmd.read_bytes().splitlines()[0] + b"\n")
    if bad == "no_command":
        cmd.write_bytes(b"")
    if bad == "failed":
        fields["ok"] = False
    if bad == "success_with_error":
        fields["error"] = {"message": "unread"}
    if bad == "other_job":
        fields["job_id"] = "other"
    if bad == "other_id":
        fields["data"]["part_ids"] = [92]
    if bad == "bad_counts":
        fields["data"]["counts"]["elements"] = True
    _write(response, fields)
    with pytest.raises(ValueError):
        client._verify_response(job, main, BAG, True, "4.13.0.1")


@pytest.mark.parametrize("status", ["failed", "unverified", "partial", "succeeded"])
def test_unverified_engines_and_missing_checks_are_never_accepted(status):
    item = JobResult(operation="inspect_model", job_id="x", status=status,
                     data={"job": True}, error={"message": "reject"} if status in {"failed", "partial"} else None,
                     checks=(CheckResult(name="full_open", status="passed"),))
    if status == "succeeded":
        client._finish(item)
    else:
        with pytest.raises(ValueError, match="not verified"):
            client._finish(item)
    with pytest.raises(ValueError, match="not verified"):
        client._finish(JobResult(operation="inspect_model", job_id="x", status="succeeded"))


def test_reference_hash_preflight_and_preview_need_no_native(tmp_path, monkeypatch):
    monkeypatch.setattr(client.BatchEngine, "run", lambda *_: pytest.fail("unexpected native process"))
    src = tmp_path / "src" / "main.k"
    src.parent.mkdir()
    src.write_bytes(b"*KEYWORD\n*NODE\n3,1,2,3\n*END\n")
    ref = {**PLAIN, "tree_sha256": client.tree.inspect(src, NAME)[1]}
    result = client.run(src, NAME, tmp_path / "out", ref)
    assert result["status"] == "preview" and not (tmp_path / "out" / "verified.json").exists()
    with pytest.raises(ValueError, match="Wrong source"):
        client.run(src, NAME, tmp_path / "wrong", {**ref, "tree_sha256": "0" * 64}, native_executable="dummy")


@pytest.mark.parametrize("version", ["4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"])
def test_real_banner_and_read_layout_are_bound_to_the_binary(tmp_path, version):
    job, main = _record(tmp_path, version)
    assert client._verify_response(job, main, BAG, True, version) == BAG
    other = "4.10.0.1" if version == "4.13.0.1" else "4.13.0.1"
    with pytest.raises(ValueError, match="header"):
        client._verify_response(job, main, BAG, True, other)
    banner = job / "lspost.cfile"
    banner.write_bytes(banner.read_bytes().replace(client._BANNERS[version], client._BANNERS[other]))
    with pytest.raises(ValueError, match="evidence|named file"):
        client._verify_response(job, main, BAG, True, other)


@pytest.mark.parametrize("old,new", [
    (b"0.057", b"nan"), (b"0.012", b"0"), (b"file =", b"file 2 ="),
    (b"element data", b"unexpected"), (b"enter.py", b"another.py"), (b"bootstrap.py", b"alias.py"),
    (b"Finished reading model", b"Finished reading model\r\nFinished reading model"),
    (b"Time to read", b"Error\r\nTime to read"),
])
def test_no_generic_legacy_fallback(tmp_path, old, new):
    job, main = _record(tmp_path, "4.11.0.1")
    msg = job / "lspost.msg"
    msg.write_bytes(msg.read_bytes().replace(old, new))
    with pytest.raises(ValueError):
        client._verify_response(job, main, BAG, True, "4.11.0.1")
