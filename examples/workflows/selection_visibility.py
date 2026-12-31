"""G03. Check actual Blank and Part flags across selections in a fresh private GUI.

Only the opt-in tests/test_selection_visibility_native.py launcher creates a desktop.
No input model or existing session is needed. All distances use the fixture's millimetres.
"""

import asyncio
import ctypes
import hashlib
import json
import os
import re
import struct
import sys
from functools import partial
from pathlib import Path

from examples.workflows.engineering_request import call, connect, require
from ls_prepost_mcp.core.contracts import JobResult

ALL = list(range(101, 107))
HIDDEN = [103, 106]
BLANK = 102
VISIBLE = [101, 104, 105]
PARTS = {"11": True, "22": False}
TIP = [4, 8, 12]
SELECTOR = dict(
    entity_type="node",
    predicate=dict(kind="boolean", operator="intersection", operands=[
        dict(kind="parts", ids=[22]),
        dict(kind="plane", origin=[25., 0., 0.], normal=[1., 0., 0.], side="positive", tolerance=0.),
    ]),
)


def fixture():
    """Three columns by two rows. The last column is a separate part."""
    cards = ["*KEYWORD", "*TITLE", "Two panel strips", "*NODE"]
    for i in range(12):
        cards.append(f"{i + 1:8d}{10 * (i % 4):16.6f}{10 * (i // 4):16.6f}{0.:16.6f}")
    cards.extend(["*SECTION_SHELL", "1,2", "1.0,1.0,1.0,1.0", "*MAT_ELASTIC", "1,7.85e-9,210000,0.3",
                  "*PART", "Primary", "11,1,1", "*PART", "End", "22,1,1", "*ELEMENT_SHELL"])
    for eid in ALL:
        row, col = divmod(eid - 101, 3)
        n = row * 4 + col + 1
        cards.append("".join(f"{v:8d}" for v in [eid, 22 if col == 2 else 11, n, n + 1, n + 5, n + 4]))
    cards.extend(["*SET_SHELL_LIST", f"{8101:10d}", f"{101:10d}{102:10d}{103:10d}", "*END"])
    return ("\n".join(cards) + "\n").encode("ascii")


def plan(tip):
    require(tip == TIP, "The disk selector did not return the three rightmost nodes")
    return [
        ("disk", "select_gui_entities", dict(entity_type="node", entity_ids=tip), tip),
        ("plane", "select_gui_nodes_by_plane", dict(point=[25., 0., 0.], normal=[1., 0., 0.],
                                                     side="positive", units="mm"), tip),
        ("part", "select_gui_entities", dict(entity_type="shell", part_ids=[11]), [101, 102, 104, 105]),
        ("hidden", "select_gui_entities", dict(entity_type="shell", part_ids=[22]), HIDDEN),
        ("active", "select_gui_entities", dict(entity_type="shell", scope="active_parts"), [101, 102, 104, 105]),
        ("intersection", "combine_gui_selections", dict(entity_type="shell", left_ids=[101, 102, 103],
                                                         right_ids=[102, 103, 104], operation="intersection"), [102, 103]),
        ("save", "save_gui_selection_buffer", dict(entity_type="shell", entity_ids=[101, 105], slot=1), [101, 105]),
        ("empty", "select_gui_entities", dict(entity_type="shell", entity_ids=[]), []),
        ("load", "load_gui_selection_buffer", dict(slot=1), [101, 105]),
        ("set", "select_gui_entities", dict(entity_type="shell", set_ids=[8101]), [101, 102, 103]),
        ("topology", "select_gui_shell_topology", dict(seed_ids=[101], feature_angle=5., scope="visible"), VISIBLE),
    ]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")


def check_display(state, raw, active, parts):
    """Independently decode every native flag. A matching aggregate count alone can hide a swap."""
    meta = state["visibility_binary"]
    require(state["part_visibility"] == parts and all(type(v) is bool for v in state["part_visibility"].values()),
            "Part visibility drift")
    require(meta["format"] == "native_display_active_v1" and meta["record_format"] == "!BqB"
            and meta["file"] == "visibility.bin" and meta["count"] == len(ALL)
            and meta["byte_count"] == len(raw) == 10 * len(ALL) and meta["sha256"] == digest(raw),
            "Invalid native display readback")
    rows = sorted(struct.iter_unpack("!BqB", raw))
    require(rows == [(2, eid, int(eid in active)) for eid in ALL], "Unexpected Blank or hidden Part members")
    require(meta["active_count"] == len(active) and meta["inactive_in_visible_parts"] == sum(
        1 for eid in ALL if eid not in active and parts["22" if eid in HIDDEN else "11"]),
        "Wrong display coverage")
    return meta["sha256"]


def check_commands(commands):
    for line in commands:
        require(not re.search(r"(?:^|;)\s*(?:pall|(?:un)?blank)(?:\s|;|$)", line, re.IGNORECASE),
                "Selection touched an all-Part or Blank command")


def observe_selection(result, session_dir, prior, label, expected):
    folder = Path(result["job_directory"]).resolve(strict=True)
    require(folder.parent == session_dir / "requests" and re.fullmatch("[0-9a-f]{32}", folder.name),
            "Selection belongs to a different session")
    before, after = (read(folder / name) for name in ("before.json", "after.json"))
    request, receipt = (read(folder / name) for name in ("request.json", "complete.json"))
    require(request["job_id"] == receipt["job_id"] == folder.name and receipt["ok"]
            and request["action"] == "gui_mesh_digest", "Mismatched native receipt")
    require(result["transaction_kind"] == "selection" and result["checkpoint_created"] is False,
            "Selection became a model edit")
    commands = request["native_commands"]
    check_commands(commands)
    verification = result["verification"]
    require(verification == read(folder / "verification.json") and verification["selected_ids"] == expected
            and verification["selected_count"] == len(expected)
            and sorted(after["selection_ids"]) == expected, "Selection differs from the independent IDs")
    require(all(verification[k] is True for k in ("geometry_unchanged", "part_visibility_preserved",
                "entity_display_active_preserved", "structural_display_active_preserved")), "Missing preservation proof")
    restored = label == "restored"
    active, parts = (ALL, dict.fromkeys(PARTS, True)) if restored else (VISIBLE, PARTS)
    raw = (folder / "visibility.bin").read_bytes()
    for state in (before, after, receipt["data"]):
        check_display(state, raw, active, parts)
        require(state["counts"]["nodes"] == 12 and state["counts"]["elements"] == 6, "Model inventory drift")
        require(state["current_state"] == prior["current_state"] and all(
            state["mesh_digest"][k] == prior["mesh_digest"][k]
            for k in ("node_ids", "coordinates", "connectivity", "part_membership")), "Scene geometry drift")
    return dict(step=label, job=folder.name, selected_ids=expected, visibility_sha256=digest(raw),
                command_sha256=digest((folder / "dispatch.cfile").read_bytes()),
                verification_sha256=digest((folder / "verification.json").read_bytes()))


def require_desktop(name):
    """Read the worker's own desktop. No desktop switch or foreground action."""
    from ctypes import wintypes as w

    require(os.name == "nt" and re.fullmatch("LSPP_[a-f0-9]{32}", name), "Expected a private desktop")
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetThreadDesktop.argtypes = [w.DWORD]
    user.GetThreadDesktop.restype = w.HANDLE
    user.GetUserObjectInformationW.argtypes = [
        w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    desktop = user.GetThreadDesktop(ctypes.WinDLL("kernel32").GetCurrentThreadId())
    observed = ctypes.create_unicode_buffer(256)
    size = w.DWORD()
    require(desktop and user.GetUserObjectInformationW(desktop, 2, observed, ctypes.sizeof(observed), ctypes.byref(size))
            and observed.value == name, "Worker is outside its requested private desktop")


async def _invoke(session, profile, sid, directory, label, operation, /, **params):
    # combine_gui_selections has its own "operation" parameter.
    print("BEGIN", profile, label, flush=True)
    raw = await call(session, profile, operation, session_id=sid, **params)
    save(directory / (label + ".json"), raw)
    require(raw["status"] == "succeeded", f"{label} failed: {raw.get('error')}")
    return raw


async def exercise(directory, profile, executable, desktop):
    require_desktop(desktop)
    work = directory / "w"
    work.mkdir()
    model = work / "panels.k"
    model.write_bytes(fixture())
    records = []
    async with connect(work, profile, executable) as session:
        opened = await call(session, profile, "start_gui_session")
        save(directory / "start.json", opened)
        sid = opened["session_id"]

        invoke = partial(_invoke, session, profile, sid, directory)

        try:
            require(opened["state"] == "ready" and opened["engine_transport"] == "win32"
                    and re.fullmatch("[a-f0-9]{32}", sid), "No owned visible GUI")
            session_dir = work / "sessions" / sid
            cfg = opened["configuration"]
            require(Path(opened["directory"]) == session_dir and Path(cfg["directory"]) == session_dir / "native-config"
                    and cfg["source_modified"] is False, "Expected a private session configuration")
            await invoke("open", "open_in_gui_session", path=str(model))
            hidden = await invoke("hide", "set_gui_part_visibility", mode="hide", part_ids=[22])
            require(hidden["data"]["visibility"] == PARTS, "Expected one hidden Part")

            async def blank(label, mode, active, **params):
                response = await invoke(label, "set_gui_entity_visibility", entity_type="shell", mode=mode, **params)
                folder = Path(response["job_directory"])
                check = response["verification"]
                require(check["changed_count"] == 1 and check["part_visibility_preserved"]
                        and check["geometry_preserved"] and check["unrequested_visibility_preserved"],
                        "Blank transition did not preserve the remaining model")
                state = read(folder / "native-state.json")
                check_display(state, (folder / "visibility.bin").read_bytes(), active, dict.fromkeys(PARTS, True))
                return state

            baseline = await blank("blank", "hide", [eid for eid in ALL if eid != BLANK], entity_ids=[BLANK])
            log = session_dir / "lspost.msg"
            start_bytes = log.read_bytes()
            query = await call(session, profile, "query_entities", path=str(model), source_kind="keyword", selector=SELECTOR)
            save(directory / "query.json", query)
            result = JobResult.model_validate(query)
            require(result.execution_accepted and result.data["read_only"], "Disk selection failed")
            tip = [n["entity_id"] for n in result.data["entities"]]
            for label, op, params, expected in plan(tip):
                reply = await invoke(label, op, **params)
                records.append(observe_selection(reply, session_dir, baseline, label, expected))
                save(directory / (label + "-checked.json"), records[-1])
            current = log.read_bytes()
            require(current.startswith(start_bytes) and len(current) > len(start_bytes), "Missing native selection log")
            delta = current[len(start_bytes):]
            (directory / "selection.log").write_bytes(delta)
            check_commands(delta.decode("ascii", errors="replace").splitlines())
            await blank("unblank", "restore_last", ALL)
            shown = await invoke("show", "set_gui_part_visibility", mode="show", part_ids=[22])
            require(shown["data"]["visibility"] == dict.fromkeys(PARTS, True), "Part could not be shown")
            final = await invoke("restored", "select_gui_entities", entity_type="shell", entity_ids=[])
            records.append(observe_selection(final, session_dir, baseline, "restored", []))
            require(len({record["job"] for record in records}) == len(records), "Reused native job")
        finally:
            closed = await call(session, profile, "close_gui_session", session_id=sid, save_checkpoint=False)
            save(directory / "closed.json", closed)
            require(closed["state"] == "closed" and closed["process_alive"] is False, "Owned session did not close")
    require(model.read_bytes() == fixture(), "Fixture bytes changed")
    save(directory / "observations.json", dict(profile=profile, session_id=sid, process_id=opened["process"]["pid"],
        model_sha256=digest(fixture()), disk_query=result.job_id, selection_log_sha256=digest(delta), selections=records))


if __name__ == "__main__":
    output, tool_profile, program, expected_desktop = sys.argv[1:]
    asyncio.run(exercise(Path(output).resolve(strict=True), tool_profile, Path(program).resolve(strict=True), expected_desktop))
