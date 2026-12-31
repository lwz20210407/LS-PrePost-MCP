"""Exercise native orientation recall in an isolated, newly created LS-PrePost session.

See tests/test_named_view_native.py for the opt-in private desktop launcher.
"""

import asyncio
import re
import sys
from pathlib import Path

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.fixture_roundtrip import fixture
from examples.workflows.selection_visibility import digest, require_desktop, save
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.view_state import compare_png_pixels

STEPS = [
    ("pose", dict(view="top", rotation_xyz_degrees=[24., 30., 0.], fit=True, zoom_scale=1.1, pan_xy=[.03, .02])),
    ("save", dict(save_native_view_name="ImpactAngle")),
    ("move", dict(view="front", fit=True, zoom_scale=1.35)),
    ("return", dict(restore_native_view_name="ImpactAngle")),
]


async def exercise(directory, profile, executable, desktop):
    require_desktop(desktop)
    work = directory / "w"
    work.mkdir()
    model = work / "impact.k"
    model.write_bytes(fixture())
    images, jobs = {}, {}
    async with connect(work, profile, executable) as session:
        opened = await call(session, profile, "start_gui_session")
        save(directory / "start.json", opened)
        sid = opened["session_id"]
        try:
            require(opened["state"] == "ready" and opened["engine_transport"] == "win32"
                    and re.fullmatch("[a-f0-9]{32}", sid), "Expected an owned Win32 session")
            root = work / "sessions" / sid
            config = opened["configuration"]
            require(Path(opened["directory"]) == root and Path(config["directory"]) == root / "native-config"
                    and config["source_modified"] is False, "Missing isolated configuration")
            loaded = await call(session, profile, "open_in_gui_session", session_id=sid, path=str(model))
            save(directory / "open.json", loaded)
            require(loaded["status"] == "succeeded", "Could not load the impact fixture")
            for label, arguments in STEPS:
                result = await call(session, profile, "set_view", context="session", session_id=sid, **arguments)
                save(directory / (label + ".json"), result)
                reply = JobResult.model_validate(result)
                require(reply.status == "succeeded" and reply.stage == "execution", f"{label} failed: {reply.error}")
                image, = reply.artifacts
                path = root / "requests" / reply.job_id / "snapshot.png"
                require(Path(image.path) == path == path.resolve(strict=True) and image.kind == "png"
                        and digest(path.read_bytes()) == image.sha256, "Unexpected view image")
                images[label], jobs[label] = path, reply.job_id
            require(len(set(jobs.values())) == len(STEPS) and reply.data["reference_request_id"] == jobs["save"],
                    "Native requests do not identify this bookmark")
            log = (root / "lspost.msg").read_bytes()
        finally:
            closed = await call(session, profile, "close_gui_session", session_id=sid, save_checkpoint=False)
            save(directory / "closed.json", closed)
            require(closed["state"] == "closed" and closed["process_alive"] is False, "Owned session did not close")
    require(model.read_bytes() == fixture(), "Source fixture changed")
    comparisons = {key: compare_png_pixels(images["save"], images[key]) for key in ("pose", "move", "return")}
    require([c["identical"] for c in comparisons.values()] == [True, False, True]
            and comparisons["return"] == reply.data["comparison"], "Native recall failed the visual comparison")
    save(directory / "observations.json", dict(profile=profile, session_id=sid, process_id=opened["process"]["pid"],
         model_sha256=digest(fixture()), jobs=jobs, comparisons=comparisons, log_sha256=digest(log)))


if __name__ == "__main__":
    output, tool_profile, program, expected_desktop = sys.argv[1:]
    asyncio.run(exercise(Path(output).resolve(strict=True), tool_profile, Path(program).resolve(strict=True), expected_desktop))
