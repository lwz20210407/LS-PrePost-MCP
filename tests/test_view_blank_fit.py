"""Do not certify a fit merely because the axes were drawn on a blank PNG."""

from pathlib import Path

import pytest
from PIL import Image

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service
from tests.test_view_tools import FakeBatch, check_artifact


@pytest.mark.parametrize("content", ["axes", "model", "changed", "uniform", "alpha"])
def test_perspective_fit_requires_interior_evidence(tmp_path, monkeypatch, content):
    model = tmp_path / "model.k"
    model.write_text("*KEYWORD\n*END\n", encoding="ascii")
    service = Service(Settings(tmp_path))
    fake = FakeBatch(tmp_path)

    def render(self, *args, **kw):
        result = fake(self, *args, **kw)
        path = fake.directory / "view.png"
        image = Image.new("RGBA", (320, 240), "white")
        if content != "uniform":
            image.paste("red", (0, 220, 40, 230))
        if content in ("model", "changed"):
            image.paste("blue", (115, 60, 155, 180))
        if content == "alpha":
            image.paste((1, 2, 3, 0), (115, 60, 155, 180))
        image.save(path)
        if content == "uniform":
            with pytest.raises(ValueError, match="Image contains no variation"):
                check_artifact(path, "png")
            result.update(status="failed", error=dict(message="Image contains no variation"), artifacts=[])
            return result
        result["artifacts"] = [check_artifact(path, "png")]
        if content == "changed":
            path.write_bytes(b"changed after render")
        return result

    monkeypatch.setattr(Service, "execute_native_program", render)
    result = service.set_view(model=str(model), view="front", projection="perspective", execute=True,
                              fit=True, save_preset_name="wide")
    job = JobResult.model_validate(result)
    assert len(fake.calls) == 1 and job.stage == "execution"
    assert job.data["commands"] == ["front", "perspective", "ac", "zoom 1"]
    if content == "model":
        assert job.execution_accepted and job.data["saved_preset"]
        return
    assert not job.execution_accepted and not list((tmp_path / "view_presets").glob("*.json"))
    if content in ("uniform", "changed"):
        assert job.status == "failed" and not job.artifacts
        return
    assert job.status == "unverified" and job.warnings and not job.data.get("saved_preset")
    assert [(c.name, c.status, c.required) for c in job.checks] == [("fit_image_content", "missing", True)]
    assert len(job.artifacts) == 1 and Path(job.artifacts[0].path) == fake.directory / "view.png"
    assert job.data["execution"]["native_returncode"] == 0