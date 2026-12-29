"""Exercise the real MCP save routes when a job's output path changes during the first read."""

import copy
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service
from tests.test_save_as_output_aliases import link_folder

pytest.importorskip("ansys.dyna.core")

from tests.test_save_model import BASELINE, deck  # noqa: E402


def _snapshot(folder):
    return {p.name: (p.read_bytes(), p.stat().st_ino) for p in folder.iterdir()}


@pytest.mark.parametrize("profile", ["compact", "full"])
@pytest.mark.parametrize("case", ["clean", "existing", "redirect", "redirect_input", "linked_input"])
def test_save_job_output_is_confined_after_preflight(tmp_path, monkeypatch, profile, case):
    main = deck(tmp_path / "source")
    work = tmp_path / "work"
    foreign = tmp_path / "unrelated"
    foreign.mkdir()
    (foreign / "keep.k").write_bytes(b"outside")
    inputs, previous = _snapshot(main.parent), _snapshot(foreign)
    calls = []
    ownership = {}

    def observe(self, action, parameters, model=None, **kwargs):
        assert action == "inspect_model"
        calls.append(Path(model))
        if len(calls) == 1:
            job, = self.jobs.root.iterdir()
            target = job / "deck"
            if case.startswith("redirect"):
                link_folder(target, main.parent if case == "redirect_input" else foreign)
            elif case in {"existing", "linked_input"}:
                target.mkdir()
                file = target / "nodes.k"
                if case == "existing":
                    file.write_bytes(b"existing bytes")
                else:
                    file.hardlink_to(main.parent / "mesh.k")
                ownership.update(_snapshot(target))
        reply = copy.deepcopy(BASELINE)
        reply["job_id"] = f"observation-{len(calls)}"
        return reply

    monkeypatch.setattr(Service, "_native", observe)
    server = build_server(Settings(work, allowed_roots=(main.parent,)), profile)
    if profile == "full":
        raw = server._tool_manager.get_tool("save_model").fn(model=str(main))
    else:
        route = server._tool_manager.get_tool("lspp_run_operation")
        raw = route.fn("save_model", {"model": str(main)}, execution="direct")
    result = JobResult.model_validate_json(json.dumps(raw, allow_nan=False))
    job, = (work / "jobs").iterdir()
    manifest = json.loads((job / "job.json").read_bytes())
    assert manifest["job_id"] == result.job_id == job.name
    assert manifest["status"] == result.status
    assert _snapshot(main.parent) == inputs and _snapshot(foreign) == previous
    target = job / "deck"
    if case == "clean":
        assert result.status == "succeeded" and result.check_status == "passed"
        assert calls == [main, target / main.name]
        assert Path(result.data["main"]).resolve() == job.resolve() / "deck" / main.name
        assert {Path(a.path).resolve() for a in result.artifacts} == {target / name for name in inputs}
        for name, (content, _) in inputs.items():
            assert (target / name).read_bytes() == content
            assert not (target / name).samefile(main.parent / name)
    else:
        assert result.status == "failed" and calls == [main]
        assert not result.artifacts and not manifest["artifacts"] and "main" not in result.data
        if ownership:
            assert _snapshot(target) == ownership
        else:
            assert target.samefile(main.parent if case == "redirect_input" else foreign)
