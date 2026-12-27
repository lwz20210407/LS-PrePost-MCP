"""Offline workflow tests. No Windows surface or native executable is touched."""

import ctypes
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from examples.workflows import _panel413 as panel
from examples.workflows import macro_panel as workflow

FIXTURES = Path(__file__).resolve().parents[1] / "examples/native/part_sets"
MODEL = FIXTURES / "panels.k"
MACRO = FIXTURES / "panel.mac"
LOG = """measure axes set 0
measure scalefactor 1
measure dist N11 N37
Nid#      11, xyz=-1,0,2
Nid#      37, xyz=0,1,2
dx=1 dy=1 dz=0 dist=1.41421
save keyword "selected.k"
"""


@pytest.fixture(autouse=True)
def local(monkeypatch, tmp_path):
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", os.pathsep.join([str(FIXTURES), str(tmp_path)]))
    monkeypatch.setattr(panel, "private_worker", lambda *a: pytest.fail("Unexpected native worker"))
    monkeypatch.setattr(panel, "execute", lambda *a: pytest.fail("Unexpected native GUI"))


def test_preview_leaves_native_binding_in_second_block(tmp_path):
    out = tmp_path / "out"
    workflow.main(
        [
            "--model",
            str(MODEL),
            "--macro",
            str(MACRO),
            "--name",
            "Inspect",
            "--output",
            str(out),
            "--parameters",
            '{"mstart":53,"mend":41,"dst":"diagonal.k"}',
        ]
    )
    request = json.loads((out / "request.json").read_bytes())
    assert request["reference"]["distance"] == pytest.approx(5**0.5)
    assert request["plan"]["blocks"] == ["AUnused", "Inspect"]
    program = (out / "run/panel.mac").read_text()
    first, second = program.split("*macro begin Inspect")
    assert "runscript" not in first and "other.k" in first
    assert 'parameter dst "diagonal.k"' in second and "parameter mstart 53" in second
    assert "measure dist N&mstart N&{mend}" in second and 'save keyword "&dst"' in second
    assert program.count("runscript") == 1 and 'receipt.scl"' in second
    assert (out / "input.k").read_bytes() == MODEL.read_bytes()
    assert not (out / "verified.json").exists()
    with pytest.raises(ValueError, match="new"):
        workflow.run(MODEL, MACRO, "Inspect", {}, out)


@pytest.mark.parametrize(
    "parameters",
    [
        {"dst": "C:/wrong.k"},
        {"dst": "/tmp/wrong.k"},
        {"dst": "../wrong.k"},
        {"dst": "aux.k"},
        {"dst": "OTHER.k"},
        {"dst": "wrong.k\nexit"},
        {"dst": "wrong.k;exit"},
        {"dst": "bad&ref.k"},
        {"mend": 11},
        {"mstart": 1001},
        {"mstart": 1.0},
        {"mstart": True},
        {"unused": 10},
    ],
)
def test_invalid_override(tmp_path, parameters):
    out = tmp_path / "bad"
    with pytest.raises(ValueError):
        workflow.run(MODEL, MACRO, "Inspect", parameters, out)
    assert not out.exists()


@pytest.mark.parametrize(
    ("original", "replacement"),
    [
        ("AUnused", "inspect"),
        ("AUnused", "bad name"),
        ("N23 N37", "N23 N37\nexit"),
        ("N&mstart", "N&mstart(n)"),
        ("N&mstart", "N1&mstart"),
        ("N23 N37", "N23 N37\nrunscript bad.scl"),
        ('"other.k"', '"D:/bad.k"'),
        ("measure axes set 0", "interactive"),
        ("&dst", "prefix&dst"),
        ("N23 N37", "N23 N37\x0c"),
        ("parameter dst", "parameter unused 5\nparameter dst"),
    ],
)
def test_all_blocks_reviewed_before_loading(original, replacement):
    raw = MACRO.read_text().replace(original, replacement, 1)
    with pytest.raises(ValueError):
        workflow.bind(raw, "Inspect", {}, Path("receipt.scl"))


def test_untrusted_model_and_desktop_refused(tmp_path, monkeypatch):
    model = tmp_path / "bad.k"
    model.write_text(MODEL.read_text().replace("*NODE", "*INCLUDE\nelsewhere.k\n*NODE"))
    with pytest.raises(ValueError, match="plain shell"):
        workflow.run(model, MACRO, "Inspect", {}, tmp_path / "out")
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(tmp_path))
    with pytest.raises(PermissionError):
        workflow.run(MODEL, MACRO, "Inspect", {}, tmp_path / "out")
    with pytest.raises(RuntimeError, match="private desktop"):
        panel.check_desktop("Default")


def observed(tmp_path):
    request = workflow.run(MODEL, MACRO, "Inspect", {}, tmp_path / "out")
    run = tmp_path / "out/run"
    for stage in ("ready", "receipt"):
        (run / (stage + ".txt")).write_text(request["nonce"] + stage + " 6\n")
    (run / "selected.k").write_bytes(MODEL.read_bytes())
    (run / "lspost.msg").write_text(LOG)
    return run, MODEL, request["plan"], request["reference"], request["nonce"]


def test_readback_evidence(tmp_path):
    result = workflow._verify(*observed(tmp_path))
    assert result["measurements"] == [{"dx": 1, "dy": 1, "dz": 0, "distance": 1.41421}]
    assert result["receipts"]["ready"] != result["receipts"]["receipt"]


@pytest.mark.parametrize(
    ("file", "text"),
    [
        ("other.k", "wrong block"),
        ("receipt.txt", "wrong 6\n"),
        ("ready.txt", "stale 6\n"),
        ("lspost.msg", LOG + "\nOutput file templsppfile_D:/foreign.k not open\n"),
        ("lspost.msg", LOG.replace("N11", "N23")),
        ("lspost.msg", LOG.replace("1.41421", "1.4")),
        ("lspost.msg", LOG + LOG),
        ("selected.k", MODEL.read_text().replace("67,1,1,2", "67,3,1,2")),
        ("selected.k", MODEL.read_text().replace("207,9", "207,7")),
        ("selected.k", MODEL.read_text().replace("53,67,37", "53,37,67")),
    ],
)
def test_wrong_export_or_echo_rejected(tmp_path, file, text):
    args = observed(tmp_path)
    (args[0] / file).write_text(text)
    with pytest.raises(ValueError):
        workflow._verify(*args)


class FakeList:
    def __init__(self):
        self.names = ["AUnused", "Inspect"]
        self.selected = -1
        self.pid = 123
        self.handle = 102
        self.u = self
        self.poll = lambda: None
        self.current = None
        self.notifications = []

    def require_interactive_desktop(self):
        pass

    def _panel_control(self, *args, **kwargs):
        return self.handle

    def _pid(self, hwnd):
        return 123

    def GetParent(self, hwnd):
        return 101

    def SendMessageTimeoutW(self, hwnd, msg, index, ptr, flags, timeout, result):
        if msg == 0x018B:
            value = len(self.names)
        elif msg == 0x018A:
            value = len(self.names[index])
        elif msg == 0x0189:
            text = ctypes.create_unicode_buffer(self.names[index])
            ctypes.memmove(ptr, text, ctypes.sizeof(text))
            value = len(self.names[index])
        elif msg == 0x0186:
            self.selected = value = index
        elif msg == 0x0111:
            self.notifications.append((hwnd, index, ptr))
            value = 0
        elif msg == 0x0188:
            value = self.selected if self.current is None else self.current
        else:
            pytest.fail("Unexpected message")
        result._obj.value = value
        return 1


def test_choose_exact_row_verify_notification():
    ui = FakeList()
    result = panel._select(ui, ui, ui.handle, ["Inspect", "AUnused"], "Inspect")
    assert result == dict(labels=ui.names, selected="Inspect", index=1)
    assert ui.notifications == [(101, 10609 | (1 << 16), 102)]


@pytest.mark.parametrize("fault", ["stale", "owner", "ambiguous", "foreign", "mismatch", "handle"])
def test_list_rejects_ambiguous_or_unowned_controls(fault):
    ui = FakeList()
    child = SimpleNamespace(pid=123, poll=lambda: None)
    if fault == "stale":
        child.poll = lambda: 0
    if fault == "owner":
        child.pid = 321
    if fault == "ambiguous":
        ui.names = ["Inspect", "Inspect"]
    if fault == "foreign":
        ui.names.append("old")
    if fault == "mismatch":
        ui.current = 0
    if fault == "handle":
        ui.handle += 1
    with pytest.raises(RuntimeError):
        panel._select(child, ui, 102, ["AUnused", "Inspect"], "Inspect")


def test_dispatch_does_not_retry_after_timeout():
    attempts = []

    def click():
        attempts.append(1)
        raise RuntimeError("Native button action timed out")

    assert panel._dispatch_once(click) == "timeout"
    assert attempts == [1]
