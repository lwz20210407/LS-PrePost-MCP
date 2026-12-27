"""Windows-only, one-shot 4.13 Macro/Exec control for the owned workflow process."""

import ctypes
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from ls_prepost_mcp.engine.processes import OwnedProcess

LIST = 10609
EXEC = 10615
MENU = ["Misc.", "Launch Macro Interface"]


def private_worker(argv, *, workflow="macro_panel"):
    # Fixed imports only. Command-line data is passed as argv, never as Python.
    if workflow == "macro_panel":
        entry = "import sys; from examples.workflows.macro_panel import main; main(sys.argv[2:], sys.argv[1])"
    elif workflow == "shell_component_macro":
        entry = "import sys; from examples.workflows.shell_component_macro import main; main(sys.argv[2:], sys.argv[1])"
    else:
        raise ValueError("Unknown private desktop workflow")
    if os.name != "nt":
        raise RuntimeError("Native Macro/Exec requires Windows")
    from ls_prepost_mcp.engine.desktop import private_desktop

    root = Path(__file__).resolve().parents[2]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(root / "src"), str(root)]))
    with private_desktop() as desktop:
        command = [
            sys.executable,
            "-B",
            "-c",
            entry,
            desktop,
            *argv,
        ]
        with OwnedProcess(
            command,
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            desktop=desktop,
        ) as child:
            output, _ = child.process.communicate(timeout=160)
            if child.process.returncode:
                raise RuntimeError(
                    "Private Macro/Exec worker failed: " + output.decode(errors="replace")[-4096:]
                )


def check_desktop(expected):
    if os.name != "nt" or not re.fullmatch("LSPP_[0-9a-f]{32}", expected):
        raise RuntimeError("Expected a dedicated private desktop")
    api = ctypes.WinDLL("user32", use_last_error=True)
    api.GetThreadDesktop.argtypes = [ctypes.c_uint32]
    api.GetThreadDesktop.restype = ctypes.c_void_p
    api.GetUserObjectInformationW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    tid = ctypes.WinDLL("kernel32").GetCurrentThreadId()
    handle = api.GetThreadDesktop(tid)
    name, needed = ctypes.create_unicode_buffer(256), ctypes.c_uint32()
    if not (
        handle
        and api.GetUserObjectInformationW(handle, 2, name, ctypes.sizeof(name), ctypes.byref(needed))
        and expected == name.value
    ):
        raise RuntimeError("Worker is not on its own private desktop")


def _live(child):
    if child.poll() is not None:
        raise RuntimeError("Owned native process exited unexpectedly")


def _wait(child, action, timeout):
    deadline = time.monotonic() + timeout
    while True:
        _live(child)
        try:
            value = action()
            if value:
                return value
        except (RuntimeError, PermissionError):
            if time.monotonic() >= deadline:
                raise
        if time.monotonic() >= deadline:
            raise TimeoutError("Timed out waiting for private Macro/Exec readback")
        time.sleep(0.1)


def _dispatch_once(action):
    # A modal handler can outlive SendMessageTimeoutW. Never retry a click.
    try:
        action()
    except RuntimeError as exc:
        if "timed out" not in str(exc):
            raise
        return "timeout"
    return "sent"


def _select(child, ui, handle, names, selected):
    """Read each item from the owned list; no implicit first-row selection."""

    def send(hwnd, message, wparam=0, lparam=0):
        _live(child)
        if not hwnd or ui._pid(hwnd) != child.pid:
            raise RuntimeError("Macro control is not owned by this child")
        result = ctypes.c_size_t()
        if not ui.u.SendMessageTimeoutW(hwnd, message, wparam, lparam, 2, 2000, ctypes.byref(result)):
            raise RuntimeError("Macro list message timed out")
        return result.value

    def row(index):
        size = send(handle, 0x018A, index)  # LB_GETTEXTLEN
        if not 0 < size < 256:
            raise RuntimeError("Unexpected macro label length")
        name = ctypes.create_unicode_buffer(256)
        length = send(handle, 0x0189, index, ctypes.addressof(name))  # LB_GETTEXT
        if length != len(name.value) or length > size:
            raise RuntimeError("Macro label changed during readback")
        return name.value

    ui.require_interactive_desktop()
    count = send(handle, 0x018B)  # LB_GETCOUNT
    if count != len(names) or not 1 <= count <= 16:
        raise RuntimeError("Unexpected macro list size")
    labels = [row(i) for i in range(count)]
    if sorted(labels) != sorted(names) or labels.count(selected) != 1:
        raise RuntimeError("Expected an exact, unambiguous macro list")
    index = labels.index(selected)
    if send(handle, 0x0186, index) != index:  # LB_SETCURSEL
        raise RuntimeError("Cannot select requested macro")
    send(ui.u.GetParent(handle), 0x0111, LIST | (1 << 16), handle)  # WM_COMMAND, LBN_SELCHANGE
    if (
        ui._panel_control("Macro", LIST, class_name="ListBox") != handle
        or send(handle, 0x0188) != index
        or row(index) != selected
    ):  # LB_GETCURSEL
        raise RuntimeError("Unexpected selected macro")
    return dict(labels=labels, selected=selected, index=index)


def execute(exe, desktop, run, nodes, nonce, plan):
    from ls_prepost_mcp.engine.environment import native_environment
    from ls_prepost_mcp.windows_transport import WindowsCommandTransport

    check_desktop(desktop)
    env, prefs = native_environment(exe, run)
    # Remove paths from saved Macro lists only in the new private copy.
    config = run / "native-config/lsppconf"
    content = re.sub(rb"(?im)^[ \t]*(macro\d+)[ \t]*=[^\r\n]*", rb"\1 = \1", config.read_bytes())
    config.write_bytes(content)

    def receipt(name):
        path = run / (name + ".txt")
        return (
            path.is_file()
            and path.stat().st_size <= 128
            and path.read_bytes().split() == [(nonce + name).encode(), str(nodes).encode()]
        )

    args = [str(exe), "m=" + str(run / "panel.mac"), "c=" + str(run / "start.cfile")]
    with (
        (run / "console.log").open("xb") as log,
        OwnedProcess(
            args,
            cwd=run,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            desktop=desktop,
        ) as child,
    ):
        process = child.process
        ui = WindowsCommandTransport(process.pid)
        _wait(process, lambda: receipt("ready"), 40)
        _wait(process, lambda: any(item["path"] == MENU for item in ui.inspect_menu()), 10)
        menu = _dispatch_once(lambda: ui.open_menu_item(MENU))
        handle = _wait(process, lambda: ui._panel_control("Macro", LIST, class_name="ListBox"), 15)
        names, selected = plan["blocks"], plan["selected"]
        fields = _select(process, ui, handle, names, selected)
        if (run / "receipt.txt").exists() or list(run.glob("*.k")):
            raise RuntimeError("Output appeared before Exec")
        _live(process)
        dispatch = _dispatch_once(lambda: ui._click_panel_control("Macro", EXEC, "Exec"))
        _wait(process, lambda: receipt("receipt"), 60)
        fields.update(
            menu_dispatch=menu, exec_dispatch=dispatch, pid=process.pid, list_control=LIST, exec_control=EXEC
        )
    return fields, prefs
