"""P06. Bind LS-PrePost's contact index and optional parenthesized CID on both passes."""

from pathlib import Path

import pytest

from ls_prepost_mcp.automation import contact_check as contact
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.jobs import fingerprint
from ls_prepost_mcp.service import Service
from tests import test_contact_check_recipe as helpers


def identified_log(commands, count, dump, label):
    return helpers.native_log(commands, count, dump).replace("for contact 1\n", f"for contact {label}\n")


@pytest.mark.parametrize("count,dump", [(0, False), (10, False), (10, True)])
@pytest.mark.parametrize("cid", [1, 17, 718])
def test_identified_count_requires_the_exact_pair(count, dump, cid):
    commands = helpers.script("parts").splitlines()
    raw = identified_log(commands, count, dump, f"1({cid})")
    assert contact.parse_log(raw, commands, dump=dump, contact_id=cid) == (count, .4 if count else 0)
    for other in (None, cid + 1):
        with pytest.raises(ValueError, match="penetration count"):
            contact.parse_log(raw, commands, dump=dump, contact_id=other)
    with pytest.raises(ValueError, match="penetration count"):
        contact.parse_log(helpers.native_log(commands, count, dump), commands, dump=dump, contact_id=cid)
    with pytest.raises(ValueError):
        contact.parse_log(raw + f"0 nodes to surface penetrations for contact 1({cid})\n",
                          commands, dump=dump, contact_id=cid)


@pytest.mark.parametrize("label", [
    "2(17)", "17", "1()", "1(017)", "1(+17)", "1(17.0)", "1( 17)", "1 (17)", "1(17) extra", "1(17)(17)",
])
def test_malformed_or_different_identity_is_not_a_clean_zero(label):
    commands = helpers.script("nodes").splitlines()
    raw = identified_log(commands, 0, False, label)
    with pytest.raises(ValueError, match="penetration count"):
        contact.parse_log(raw, commands, dump=False, contact_id=17)


@pytest.mark.parametrize("cid", [False, True, 0, -1, 17., "17"])
def test_count_parser_never_coerces_expected_metadata(cid):
    commands = helpers.script("eroding").splitlines()
    with pytest.raises(ValueError, match="expected contact ID"):
        contact.parse_log(identified_log(commands, 0, False, f"1({cid})"), commands, dump=False, contact_id=cid)


@pytest.mark.parametrize("dump", [False, True])
def test_script_verifier_uses_the_input_identity_for_both_passes(tmp_path, monkeypatch, dump):
    # The existing helper supplies a mock script manifest, logs, digests, completion and (on dump) vectors.
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(Settings, "native_executable", lambda self: Path(__file__).resolve())
    path = tmp_path / "model.k"
    path.write_bytes(b"*KEYWORD\n*END\n")
    commands = helpers.script("parts").splitlines()
    plan = contact.Input(path, fingerprint(path), dict(nodes=77, elements=24, states=1), contact.SURFACE + "_ID",
                         set(range(101, 110)), {38}, {}, commands, contact_id=17)
    plain = helpers.native_log

    def identified(steps, count, report):
        return plain(steps, count, report).replace("for contact 1\n", "for contact 1(17)\n")

    monkeypatch.setattr(helpers, "native_log", identified)
    code = "\n".join(commands + ([contact.DUMP] if dump else [])) + "\n"
    outputs = [contact.REPORT] if dump else []
    receipt = helpers.fake_native(service, path, code, outputs, plan.counts, None)
    summary, rows = contact._verify(service, plan, receipt, code, outputs)
    assert summary["count"] == 10 and len(rows) == (10 if dump else 0)
    plan.contact_id = 18
    with pytest.raises(ValueError, match="penetration count"):
        contact._verify(service, plan, receipt, code, outputs)
