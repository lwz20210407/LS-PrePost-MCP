"""P03.3: unit-declaration boundary on edit_keywords for creating MAT / EOS / SECTION cards.

Ensures callers cannot bypass explicit unit declarations via low-level ``insert`` (card or text)
or malformed truthy ``units`` values on property recipes, while preserving legitimate edits,
non-property inserts, newline-injection guards, MCP full/compact compatibility, and direct
``edit_deck`` backward compatibility.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.operations import edit_deck
from ls_prepost_mcp.service import Service

pytest.importorskip("ansys.dyna.core")

CORNERS = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
STEEL = {"ro": 7.8e-9, "e": 210000.0, "pr": 0.3}
OMITTED = object()

INVALID_UNITS = [
    pytest.param(OMITTED, id="omitted"),
    pytest.param(None, id="none"),
    pytest.param("", id="empty"),
    pytest.param("   ", id="spaces"),
    pytest.param("\t", id="tab"),
    pytest.param("\n", id="newline"),
    pytest.param(True, id="bool-true"),
    pytest.param(1, id="int-one"),
    pytest.param(1.5, id="float"),
    pytest.param({}, id="empty-dict"),
    pytest.param({"system": "mm-t-s"}, id="nonempty-dict"),
    pytest.param([], id="empty-list"),
    pytest.param(["mm-t-s"], id="nonempty-list"),
    pytest.param("mm\n-t-s", id="multiline"),
    pytest.param("mm\r-t-s", id="carriage-return"),
    pytest.param("\x00mm", id="nul-char"),
    pytest.param("mm\tkg", id="embedded-tab"),
    pytest.param("u" * 101, id="too-long"),
]


def _write_deck(root: Path) -> Path:
    source_dir = root / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    lines = ["*KEYWORD", "*NODE"]
    lines += [f"{i + 1:>8}{float(x):>16}{float(y):>16}{float(z):>16}" for i, (x, y, z) in enumerate(CORNERS)]
    lines += [
        "*ELEMENT_SOLID",
        f"{1:>8}{1:>8}" + "".join(f"{n:>8}" for n in range(1, 9)),
        "*PART",
        "cube",
        f"{1:>10}{1:>10}{1:>10}",
        "*SECTION_SOLID",
        f"{1:>10}{1:>10}",
        "*MAT_ELASTIC",
        f"{1:>10}{7.8e-9:>10}{210000.0:>10}{0.3:>10}",
        "*MAT_ELASTIC",
        f"{9:>10}{2.7e-9:>10}{70000.0:>10}{0.33:>10}",
        "*END",
    ]
    path = source_dir / "cube.k"
    path.write_bytes(("\n".join(lines) + "\n").encode("ascii"))
    return path


@pytest.fixture()
def env(tmp_path: Path) -> tuple[Service, Path]:
    source = _write_deck(tmp_path)
    service = Service(Settings(tmp_path / "work", allowed_roots=(source.parent,)))
    return service, source


def _with_units(edit: dict, units: object) -> dict:
    payload = copy.deepcopy(edit)
    if units is OMITTED:
        payload.pop("units", None)
    else:
        payload["units"] = units
    return payload


def _assert_rejected(service: Service, source: Path, edits: list[dict], *,
                     failed_edit: int = 0, match: str = "units") -> dict:
    before = source.read_bytes()
    raw = service.edit_keywords(str(source), edits)
    result = JobResult.model_validate(json.loads(json.dumps(raw)), strict=False)
    assert result.status == "failed", f"Expected failure for {edits!r}, got {raw!r}"
    assert result.error and match in result.error["message"].lower(), result.error
    assert result.data.get("failed_edit") == failed_edit
    assert not result.artifacts and "main" not in result.data
    assert not (service.settings.workspace / "jobs" / result.job_id / "deck").exists()
    assert source.read_bytes() == before
    return raw


# ---------------------------------------------------------------------------
# 1. PROPERTY_OPS (and add_boundary) reject missing or invalid unit labels
# ---------------------------------------------------------------------------

PROPERTY_OP_CASES = [
    pytest.param({"op": "add_material", "recipe": "elastic", "mid": 2, "params": STEEL}, id="add_material"),
    pytest.param(
        {"op": "add_eos", "recipe": "gruneisen", "eosid": 2, "params": {"c": 4.57e6, "s1": 1.49, "gamao": 1.93}},
        id="add_eos",
    ),
    pytest.param({"op": "add_section", "recipe": "solid", "secid": 2, "params": {"elform": 1}}, id="add_section"),
    pytest.param({"op": "add_hourglass", "hgid": 2, "params": {"ihq": 4, "qm": 0.05}}, id="add_hourglass"),
]


@pytest.mark.parametrize("base_edit", PROPERTY_OP_CASES)
@pytest.mark.parametrize("units", INVALID_UNITS)
def test_property_ops_reject_missing_and_invalid_units(env: tuple[Service, Path], base_edit: dict,
                                                       units: object) -> None:
    service, source = env
    _assert_rejected(service, source, [_with_units(base_edit, units)])


@pytest.mark.parametrize("units", [OMITTED, None, "", "   ", True, 1, "mm\n-t-s", "\x00mm", "u" * 101])
def test_add_boundary_also_rejects_invalid_units(env: tuple[Service, Path], units: object) -> None:
    service, source = env
    edit = _with_units({"op": "add_boundary", "kind": "spc", "dofs": "all", "target": {"nodes": [1]}}, units)
    _assert_rejected(service, source, [edit])


# ---------------------------------------------------------------------------
# 2. Low-level insert (card) cannot bypass unit declarations for MAT/EOS/SECTION
# ---------------------------------------------------------------------------

CARD_BYPASS_CASES = [
    pytest.param(
        {"keyword": "*MAT_ELASTIC", "fields": {"mid": 2, "ro": 2.7e-9, "e": 70000.0, "pr": 0.33}},
        id="mat-elastic",
    ),
    pytest.param(
        {"keyword": "*MAT_001", "fields": {"mid": 2, "ro": 2.7e-9, "e": 70000.0, "pr": 0.33}},
        id="mat-001-numeric-alias",
    ),
    pytest.param(
        {"keyword": "*MAT_015", "fields": {"mid": 2}},
        id="mat-015-incomplete-defaults",
    ),
    pytest.param(
        {"keyword": "*MAT_ELASTIC_TITLE", "fields": {"title": "al", "mid": 2, "ro": 2.7e-9, "e": 70000.0, "pr": 0.33}},
        id="mat-elastic-title",
    ),
    pytest.param(
        {"keyword": "*MAT_ELASTIC_PERI", "fields": {"mid": 2, "ro": 2200.0, "e": 1.8e12}},
        id="mat-peri-nonzero-unit-defaults",
    ),
    pytest.param(
        {"keyword": "*MAT_ADD_EROSION", "fields": {"mid": 1}},
        id="mat-add-erosion",
    ),
    pytest.param(
        {"keyword": "*mat_elastic", "fields": {"mid": 2, "ro": 2.7e-9, "e": 70000.0, "pr": 0.33}},
        id="mat-lowercase",
    ),
    pytest.param(
        {"keyword": " *MAT_ELASTIC+ ", "fields": {"mid": 2, "ro": 2.7e-9, "e": 70000.0, "pr": 0.33}},
        id="mat-whitespace-and-long-flag",
    ),
    pytest.param(
        {"keyword": "*EOS_GRUNEISEN", "fields": {"eosid": 2, "c": 4.57e6, "s1": 1.49, "gamao": 1.93}},
        id="eos-gruneisen",
    ),
    pytest.param(
        {"keyword": "*EOS_LINEAR_POLYNOMIAL", "fields": {"eosid": 2, "c1": 1.0e5}},
        id="eos-linear-polynomial",
    ),
    pytest.param(
        {"keyword": "*EOS_004", "fields": {"eosid": 2, "c": 4.57e6, "s1": 1.49, "gamao": 1.93}},
        id="eos-004-numeric-alias",
    ),
    pytest.param(
        {"keyword": "*eos_gruneisen_title", "fields": {"title": "g", "eosid": 2, "c": 4.57e6, "s1": 1.49, "gamao": 1.93}},
        id="eos-lowercase-title",
    ),
    pytest.param(
        {"keyword": "*SECTION_SOLID", "fields": {"secid": 2, "elform": 1}},
        id="section-solid",
    ),
    pytest.param(
        {"keyword": "*SECTION_SHELL", "fields": {"secid": 2, "elform": 16, "t1": 2.0}},
        id="section-shell-defaults",
    ),
    pytest.param(
        {"keyword": "*SECTION_BEAM", "fields": {"secid": 2, "elform": 1}},
        id="section-beam",
    ),
    pytest.param(
        {"keyword": "*section_solid_title", "fields": {"title": "s", "secid": 2, "elform": 1}},
        id="section-lowercase-title",
    ),
]


@pytest.mark.parametrize("card", CARD_BYPASS_CASES)
def test_insert_card_property_without_units_is_refused(env: tuple[Service, Path], card: dict) -> None:
    service, source = env
    _assert_rejected(service, source, [{"op": "insert", "card": card}])


@pytest.mark.parametrize("units", [None, "", "   ", True, 1, ["mm-t-s"], "mm\n-t-s", "\x00mm", "mm\tkg", "u" * 101])
@pytest.mark.parametrize("card", [
    {"keyword": "*MAT_ELASTIC", "fields": {"mid": 2, "ro": 2.7e-9, "e": 70000.0, "pr": 0.33}},
    {"keyword": "*EOS_GRUNEISEN", "fields": {"eosid": 2, "c": 4.57e6, "s1": 1.49, "gamao": 1.93}},
    {"keyword": "*SECTION_SOLID", "fields": {"secid": 2, "elform": 1}},
])
def test_insert_card_property_rejects_invalid_units(env: tuple[Service, Path], card: dict, units: object) -> None:
    service, source = env
    _assert_rejected(service, source, [{"op": "insert", "units": units, "card": card}])


# ---------------------------------------------------------------------------
# 3. Low-level insert (text) cannot bypass unit declarations for MAT/EOS/SECTION
# ---------------------------------------------------------------------------

TEXT_BYPASS_CASES = [
    pytest.param("*MAT_ELASTIC\n         2   2.7e-09   70000.0      0.33\n", id="raw-mat-elastic"),
    pytest.param("*EOS_GRUNEISEN\n         2   4.57e+6      1.49      1.93\n", id="raw-eos-gruneisen"),
    pytest.param("*SECTION_SOLID\n         2         1\n", id="raw-section-solid"),
    pytest.param("*SECTION_SHELL\n         2        16\n       2.0       2.0       2.0       2.0\n", id="raw-section-shell"),
    pytest.param("*mat_elastic\n         2   2.7e-09   70000.0      0.33\n", id="lowercase-mat"),
    pytest.param("*MAT_ELASTIC+\n         2   2.7e-09   70000.0      0.33\n", id="long-flag-mat"),
    pytest.param("*SECTION_SHELL%\n         2        16\n       2.0       2.0       2.0       2.0\n", id="i10-flag-section"),
    pytest.param(
        "$ benign header\n*CONTROL_TERMINATION\n    0.0010\n*MAT_ELASTIC\n         2   2.7e-09   70000.0      0.33\n",
        id="smuggled-after-control-and-comment",
    ),
    pytest.param(
        "\xef\xbb\xbf*MAT_ELASTIC\n         2   2.7e-09   70000.0      0.33\n",
        id="latin1-utf8-bom-mat",
    ),
    pytest.param(
        "\ufeff*EOS_GRUNEISEN\n         2   4.57e+6      1.49      1.93\n",
        id="unicode-bom-eos",
    ),
]


@pytest.mark.parametrize("text", TEXT_BYPASS_CASES)
def test_insert_text_property_without_units_is_refused(env: tuple[Service, Path], text: str) -> None:
    service, source = env
    _assert_rejected(service, source, [{"op": "insert", "text": text}])


@pytest.mark.parametrize("units", [None, "", "   ", True, 1, "mm\n-t-s", "\x00mm"])
def test_insert_text_property_rejects_invalid_units(env: tuple[Service, Path], units: object) -> None:
    service, source = env
    text = "*SECTION_SOLID\n         2         1\n"
    _assert_rejected(service, source, [{"op": "insert", "units": units, "text": text}])


@pytest.mark.parametrize("edit", [
    {"op": "insert", "card": "not-a-dict"},
    {"op": "insert", "card": {"keyword": 123, "fields": {}}},
    {"op": "insert", "card": {"keyword": "*MAT_ELASTIC", "fields": "not-a-dict"}},
    {"op": "insert", "text": 12345},
])
def test_insert_rejects_malformed_containers_atomically(env: tuple[Service, Path], edit: dict) -> None:
    service, source = env
    raw = _assert_rejected(service, source, [edit], match="")
    assert raw["error"]["message"].strip()


# ---------------------------------------------------------------------------
# 4. Atomic batch rollback on late unit-declaration refusal
# ---------------------------------------------------------------------------

def test_atomic_batch_rollback_on_late_property_insert_without_units(env: tuple[Service, Path]) -> None:
    service, source = env
    edits = [
        {"op": "set", "keyword": "*MAT_ELASTIC", "match": {"mid": 1}, "field": "e", "value": 205000.0},
        {"op": "insert", "card": {"keyword": "*EOS_GRUNEISEN",
                                  "fields": {"eosid": 2, "c": 4.57e6, "s1": 1.49, "gamao": 1.93}}},
    ]
    raw = _assert_rejected(service, source, edits, failed_edit=1)
    assert raw["data"]["applied_before_failure"] == 1


# ---------------------------------------------------------------------------
# 5. Legitimate creation WITH explicit units succeeds (recipes + low-level insert)
# ---------------------------------------------------------------------------

def test_property_ops_succeed_and_strip_valid_units(env: tuple[Service, Path]) -> None:
    service, source = env
    before = source.read_bytes()
    edits = [
        {"op": "add_material", "units": " mm-t-s ", "recipe": "elastic", "mid": 2,
         "params": {"ro": 2.7e-9, "e": 70000.0, "pr": 0.33}},
        {"op": "add_eos", "units": "mm-t-s", "recipe": "gruneisen", "eosid": 2,
         "params": {"c": 4.57e6, "s1": 1.49, "gamao": 1.93}},
        {"op": "add_section", "units": "mm-t-s", "recipe": "solid", "secid": 2, "params": {"elform": 1}},
        {"op": "add_hourglass", "units": "mm-t-s", "hgid": 2, "params": {"ihq": 4, "qm": 0.05}},
    ]
    result = JobResult.model_validate(service.edit_keywords(str(source), edits))
    assert result.status == "succeeded" and result.check_status == "passed"
    assert [s["units"] for s in result.data["summaries"]] == ["mm-t-s"] * 4
    saved = KeywordDeck.load(result.data["main"])
    assert saved.get(saved.find("*MAT_ELASTIC", mid=2)[0][0], "e").value == pytest.approx(70000.0)
    assert saved.get(saved.find("*EOS_GRUNEISEN", eosid=2)[0][0], "s1").value == pytest.approx(1.49)
    assert saved.get(saved.find("*SECTION_SOLID", secid=2)[0][0], "elform").value == 1
    assert source.read_bytes() == before


def test_low_level_insert_card_and_text_succeed_with_declared_units(env: tuple[Service, Path]) -> None:
    service, source = env
    before = source.read_bytes()
    edits = [
        {"op": "insert", "units": "mm-t-s", "card": {
            "keyword": "*MAT_ELASTIC_TITLE",
            "fields": {"title": "al", "mid": 2, "ro": 2.7e-9, "e": 70000.0, "pr": 0.33},
        }},
        {"op": "insert", "units": "mm-t-s", "card": {
            "keyword": "*EOS_GRUNEISEN",
            "fields": {"eosid": 2, "c": 4.57e6, "s1": 1.49, "gamao": 1.93},
        }},
        {"op": "insert", "units": "mm-t-s", "card": {
            "keyword": "*SECTION_SHELL",
            "fields": {"secid": 2, "elform": 16, "t1": 2.0, "t2": 2.0, "t3": 2.0, "t4": 2.0},
        }},
        {"op": "insert", "units": "SI", "card": {
            "keyword": "*MAT_ELASTIC_PERI",
            "fields": {"mid": 3, "ro": 2200.0, "e": 1.8e12},
        }},
        {"op": "insert", "units": "mm-t-s",
         "text": "*MAT_ELASTIC\n         4   7.8e-09  200000.0       0.3\n"},
        {"op": "insert", "units": "mm-t-s",
         "text": "*SECTION_SOLID\n         3         1\n"},
    ]
    result = JobResult.model_validate(service.edit_keywords(str(source), edits))
    assert result.status == "succeeded" and result.check_status == "passed"
    saved = KeywordDeck.load(result.data["main"])
    assert saved.get(saved.find("*MAT_ELASTIC", mid=2)[0][0], "ro").value == pytest.approx(2.7e-9)
    assert saved.get(saved.find("*MAT_ELASTIC", mid=4)[0][0], "e").value == pytest.approx(200000.0)
    assert saved.get(saved.find("*EOS_GRUNEISEN", eosid=2)[0][0], "gamao").value == pytest.approx(1.93)
    assert saved.get(saved.find("*SECTION_SHELL", secid=2)[0][0], "t1").value == pytest.approx(2.0)
    assert saved.get(saved.find("*SECTION_SOLID", secid=3)[0][0], "elform").value == 1
    assert saved.find("*MAT_ELASTIC_PERI", mid=3)
    assert source.read_bytes() == before


# ---------------------------------------------------------------------------
# 6. Legitimate edits, non-property inserts, newline guard, CompactTools & edit_deck compat
# ---------------------------------------------------------------------------

def test_legitimate_edits_and_non_property_inserts_do_not_require_units(env: tuple[Service, Path]) -> None:
    service, source = env
    before = source.read_bytes()
    edits = [
        {"op": "set", "keyword": "*MAT_ELASTIC", "match": {"mid": 1}, "field": "e", "value": 200000.0},
        {"op": "set", "keyword": "*SECTION_SOLID", "match": {"secid": 1}, "field": "elform", "value": 2},
        {"op": "set_part", "pid": 1, "mid": 1, "secid": 1},
        {"op": "add_part", "pid": 2, "title": "extra", "mid": 1, "secid": 1},
        {"op": "delete", "keyword": "*MAT_ELASTIC", "match": {"mid": 9}},
        {"op": "set_control", "recipe": "termination", "params": {"endtim": 1e-3}},
        {"op": "insert", "card": {"keyword": "*DATABASE_BINARY_D3PLOT", "fields": {"dt": 1e-4}}},
        {"op": "insert", "text": "*TITLE\nbenign title\n"},
        {"op": "insert", "text": "*SET_NODE_LIST\n         5\n         1         2\n"},
    ]
    result = JobResult.model_validate(service.edit_keywords(str(source), edits))
    assert result.status == "succeeded" and result.check_status == "passed"
    saved = KeywordDeck.load(result.data["main"])
    assert saved.get(saved.find("*MAT_ELASTIC", mid=1)[0][0], "e").value == pytest.approx(200000.0)
    assert saved.get(saved.find("*SECTION_SOLID", secid=1)[0][0], "elform").value == 2
    assert not saved.find("*MAT_ELASTIC", mid=9)
    assert saved.find("*PART", pid=2)
    assert saved.find("*SET_NODE_LIST", sid=5)
    assert source.read_bytes() == before


@pytest.mark.parametrize("edit", [
    {"op": "insert", "units": "   ", "card": {"keyword": "*CONTROL_TERMINATION", "fields": {"endtim": 1e-3}}},
    {"op": "insert", "units": True, "text": "$ benign comment\n"},
])
def test_non_property_insert_still_rejects_explicit_invalid_units(env: tuple[Service, Path], edit: dict) -> None:
    service, source = env
    _assert_rejected(service, source, [edit])


def test_newline_injection_guard_still_reports_line_breaks_before_missing_units(env: tuple[Service, Path]) -> None:
    service, source = env
    edit = {
        "op": "insert",
        "card": {
            "keyword": "*MAT_ELASTIC_TITLE",
            "fields": {"title": "m\n*CONTROL_TERMINATION", "mid": 5, "ro": 1.0, "e": 1.0, "pr": 0.3},
        },
    }
    _assert_rejected(service, source, [edit], match="line breaks")


def test_compact_tools_dispatch_parity_and_unchanged_schema(env: tuple[Service, Path]) -> None:
    service, source = env
    compact = CompactTools(service)
    schema = compact.lspp_describe_operation("edit_keywords")["input_schema"]
    assert set(schema["properties"]) == {"model", "edits", "allow_new_dangling"}
    assert schema["additionalProperties"] is False

    before = source.read_bytes()
    rejected = JobResult.model_validate(
        compact.lspp_run_operation(
            "edit_keywords",
            {
                "model": str(source),
                "edits": [{"op": "insert", "card": {"keyword": "*MAT_ELASTIC",
                                                    "fields": {"mid": 2, "ro": 2.7e-9, "e": 70000.0, "pr": 0.33}}}],
            },
            "direct",
        )
    )
    assert rejected.status == "failed" and "units" in rejected.error["message"].lower()
    assert not rejected.artifacts and source.read_bytes() == before

    accepted = JobResult.model_validate(
        compact.lspp_run_operation(
            "edit_keywords",
            {
                "model": str(source),
                "edits": [{"op": "insert", "units": "mm-t-s",
                           "card": {"keyword": "*MAT_ELASTIC",
                                    "fields": {"mid": 2, "ro": 2.7e-9, "e": 70000.0, "pr": 0.33}}}],
            },
            "direct",
        )
    )
    assert accepted.status == "succeeded" and accepted.check_status == "passed"
    assert KeywordDeck.load(accepted.data["main"]).find("*MAT_ELASTIC", mid=2)


def test_direct_edit_deck_backward_compatibility_and_strict_opt_in(tmp_path: Path) -> None:
    source = _write_deck(tmp_path)
    raw_insert = [{"op": "insert", "card": {"keyword": "*MAT_ELASTIC",
                                            "fields": {"mid": 2, "ro": 2.7e-9, "e": 70000.0, "pr": 0.33}}}]
    # Default edit_deck preserves internal engine compatibility for raw inserts without units.
    compat = edit_deck(str(source), raw_insert, output_dir=str(tmp_path / "compat_out"))
    assert compat["status"] == "succeeded" and compat["written"]
    assert KeywordDeck.load(compat["save"]["main"]).find("*MAT_ELASTIC", mid=2)

    # Explicit require_property_units=True enforces the edit_keywords boundary.
    strict = edit_deck(str(source), raw_insert, output_dir=str(tmp_path / "strict_out"),
                       require_property_units=True)
    assert strict["status"] == "failed" and not strict["written"]
    assert "units" in strict["error"].lower() and not (tmp_path / "strict_out").exists()

    # PROPERTY_OPS always enforce strict unit validation even on direct edit_deck calls.
    bad_prop = edit_deck(str(source), [{"op": "add_material", "units": "   ", "recipe": "elastic", "params": STEEL}],
                         output_dir=str(tmp_path / "bad_prop_out"))
    assert bad_prop["status"] == "failed" and not bad_prop["written"]
    assert "units" in bad_prop["error"].lower() and not (tmp_path / "bad_prop_out").exists()
