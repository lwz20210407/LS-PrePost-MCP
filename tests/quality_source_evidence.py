"""Verify the exact change between the archived and current quality readers."""
import hashlib
import subprocess
from pathlib import Path

from tests.assembly_source_evidence import OPERATIONS, check_assembly_source
from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service
from tests.mixed_pick_evidence import before_mixed_picks
from tests.part_endpoint_evidence import SOURCE_PAIRS, check_endpoint_source

ROOT = Path(__file__).resolve().parents[1]
QUALITY = "src/ls_prepost_mcp/domain/model/quality.py"
BEFORE = "d113924c7aa56df6595c6d7d6059c53b69d0958ab4fe48279888cef038f9bd43"
AFTER = "bda875f4438704deac6f765e3fd28bd9e0612f51376f1ccfa40acc2579f25803"


def check_after_d75(path, measured):
    """Reconstruct the archived reader and caller. All other modules are unchanged."""
    if path == SERVICE_NAME:
        return check_nonexport_service(ROOT / path, measured)
    raw = before_mixed_picks(ROOT / path)
    if path == OPERATIONS:
        check_assembly_source(path, measured)
        return
    if path in SOURCE_PAIRS:
        check_endpoint_source(path, measured)
        return
    if path == "src/ls_prepost_mcp/domain/model/joint_checks.py":
        # Check the D75 reader, D102 motor correction and the subsequent N3=0 point check.
        assert measured == "22a398625ad7fa11e31e5b6998bbf03166305dee3341379da6df0a68f8a42956"
        assert hashlib.sha256(raw).hexdigest() == "9fe1f2426beae438f43a25e6bbc3be767e00ac2145b51e72999fbdb823248c82"
        motor = "051925d6df46bd9e68cbbd1d01eea7fdf98a7c0d"
        raw = subprocess.check_output(["git", "show", motor + ":" + path], cwd=ROOT, timeout=15)
        assert hashlib.sha256(raw).hexdigest() == "50f2a61a3d75d7b7efb8f31c6ebbb182fc9c253b681943c701b9db73570cccfa"
        prior = "a6dde2a55e0040b92b77af25596cbc47468134ff"
        raw = subprocess.check_output(["git", "show", prior + ":" + path], cwd=ROOT, timeout=15)
    elif path == QUALITY:
        assert measured == BEFORE
        assert hashlib.sha256(raw).hexdigest() == AFTER
        detail = (
            b'            count = int(other.sum())\n'
            b'            ids = eids[other][:200].tolist()\n'
            b'            sample = dict(count=count, ids=ids, ids_truncated=count > len(ids))\n'
            b'            solids["other_degenerate_solids"] = dict(**sample, note="pentahedra/pyramids not graded")\n'
            b'            excluded.append(dict(keyword="*ELEMENT_SOLID", reason="unsupported solid connectivity", **sample))\n'
        )
        prior = (b'            solids["other_degenerate_solids"] = {"count": int(other.sum()), '
                 b'"note": "pentahedra/pyramids not graded"}\n')
        assert raw.count(detail) == 1
        raw = raw.replace(detail, prior)
    elif path == "examples/workflows/solid_keyword_audit.py":
        # The caller learned to expect the missing-node case after the D75 run.
        assert measured == "b6463294b842de0625f52acc153963d52df55d00afae2e773787fb59868cc222"
        assert hashlib.sha256(raw).hexdigest() == "fa898df6fb250323dc7ebc6d141e4c5469580ccfa7c96f6df18a9c83d1adbea0"
        prefix, rest = raw.split(b"def _host_coverage(")
        raw = prefix + b"def host_findings(" + rest.split(b"def host_findings(")[1]
        raw = raw.replace(b'host["mesh_checked"] is True', b'host["mesh_checked"] is host["complete"] is True')
        raw = raw.replace(b"    coverage = _host_coverage(name, host)\n", b"")
        raw = raw.replace(b"quality_coverage=coverage, errors=", b"errors=")
    elif path == "tests/test_solid_keyword_audit.py":
        assert measured == "6cfc4c10b3ecbf9d8bf782839e641a47c7c0eddf9db938427c625f180b65f140"
        assert hashlib.sha256(raw).hexdigest() == "97c92e60aa31311651cd4b9fadfb4bc34f045f13f3463cabc4f7bedfdb76ddc8"
        raw, _ = raw.split(b"\n\ndef _coverage_case():")
    assert hashlib.sha256(raw).hexdigest() == measured, path
