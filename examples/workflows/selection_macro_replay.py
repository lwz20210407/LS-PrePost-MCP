"""Replay one reference-node selection after reproducing a specific state preview.

An explicit preview SHA-256 ties the requested model, result family, time and
macro to the prior review. The displayed node is on the original keyword mesh.
No Macro panel or session is used. The result state is a host-side precondition.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
from pathlib import Path

from examples.workflows import mcp_macro_replay as replay
from examples.workflows import selection_macro_preview as preview
from examples.workflows.engineering_request import require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family


def approved(path, expected, profile):
    raw = path.read_bytes()
    require(re.fullmatch("[0-9a-f]{64}", expected) and replay.sha(raw) == expected,
            "Preview SHA-256 differs")
    data = replay.parameter_object(raw.decode("utf8"))
    require(data["status"] == "prepared" and data["profile"] == profile,
            "Expected a prepared state preview for this profile")
    return data["state_binding"]


def confirm(bundle, binding):
    uid = binding["node_id"]
    require(type(uid) is int and uid > 0 and bundle["status"] == "prepared"
            and bundle["selection_kind"] == "pick_node" and bundle["expected_selection"] == [uid]
            and type(bundle["entity_id"]) is int and bundle["entity_id"] == uid
            and all(bundle[k] == binding[k] for k in ("model_sha256", "source_sha256", "macro", "bundle_sha256")),
            "Prepared reference pick differs from the reviewed state preview")


async def run(*, model, d3plot, report, source, reviewed, preview_sha256, output,
              native_executable, profile="compact", launch_mode="c"):
    require(profile in ("compact", "full") and launch_mode in ("c", "runc"), "Invalid mode")
    reviewed = replay.checked_path(reviewed)
    binding = approved(reviewed, preview_sha256, profile)
    model, d3plot, source, report, exe = map(replay.checked_path,
                                            (model, d3plot, source, report, native_executable))
    root_guard((output.absolute().parent,))(output.absolute())
    output = output.resolve()
    require(not output.exists() and not output.is_relative_to(d3plot.parent),
            "Use a fresh output directory outside the result family")
    snapshot = plan_family(d3plot, root_guard((d3plot.parent,))).capture()
    require({Path(x["path"]).name: x["sha256"] for x in snapshot.records} == binding["results"],
            "The result family differs from the reviewed preview")

    def unchanged():
        snapshot.verify()
        require(digest(model) == binding["model_sha256"] and digest(source) == binding["source_sha256"]
                and digest(report) == binding["selection_sha256"] and digest(reviewed) == preview_sha256,
                "State evidence or macro input changed")

    unchanged()
    rebuilt = await preview.run(model, d3plot, report, source, binding["macro"],
                                binding["state"], binding["time"], output / "recheck", profile)
    require(rebuilt["status"] == "prepared" and rebuilt["state_binding"] == binding,
            "Recomputed selection disagrees with the reviewed preview")

    def before_execute(summary):
        unchanged()
        confirm(summary, binding)

    executed = await replay.run(model, source, binding["macro"], output / "batch", profile=profile,
                                selector=binding["selector"], launch_mode=launch_mode,
                                native_executable=exe, before_execute=before_execute)
    unchanged()
    require(executed["status"] == "succeeded" and executed["bundle_sha256"] == binding["bundle_sha256"]
            and executed["selection"]["user_ids"] == [binding["node_id"]],
            "Native selection differs from reviewed reference node")
    result = dict(status="succeeded", profile=profile, mode=launch_mode,
                  preview_sha256=preview_sha256, state_binding=binding,
                  native_job_id=executed["native_job_id"], selection=executed["selection"],
                  export_sha256=executed["export_sha256"],
                  scope="Reference keyword geometry. Host state check and single-block command-file replay.")
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "d3plot", "report", "source", "reviewed", "native-executable", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--preview-sha256", required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--launch-mode", choices=("c", "runc"), default="c")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), indent=2, allow_nan=False))
