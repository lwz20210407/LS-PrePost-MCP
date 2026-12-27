"""Contact Check receipt validation with generated logs. No native process is launched."""

from pathlib import Path

import pytest

from examples.workflows import contact_readback as check


def result_for(family, overlap):
    hosts = {n: .4 for n in check.NODES} if overlap else {}
    values = {i: -value for i, value in hosts.items()}
    if overlap and family == "surface":
        values[38] = .4
    count = len(values)
    log = [check.CHECKS[family], f"{count} nodes to surface penetrations for contact 1"]
    if overlap:
        log += ["Largest penetration. dist.: 0.400000", 'inipene dump  "nodal-penetrations.txt"',
                f"{count} penetrating nodes written to file: nodal-penetrations.txt"]
    log.append("exit")
    text = "\n".join(f"{n} 0 -0.000000 {z:.6f}" for n, z in values.items()) or None
    return hosts, "\n".join(log), text


@pytest.mark.parametrize("family,overlap,count", [
    ("surface", True, 10), ("nodes", True, 9), ("surface", False, 0), ("nodes", False, 0),
])
def test_only_surface_overlap_has_a_reverse_node(family, overlap, count):
    hosts, log, text = result_for(family, overlap)
    result = check.compare_native(family, overlap, hosts, log, text)
    assert result["matched_a_to_b"] == sorted(hosts)
    assert result["additional_plate_nodes"] == ([38] if count == 10 else [])
    assert result["native_count"] == count
    assert result["exact_node_set_agreement"] is (count != 10)


@pytest.mark.parametrize("what", ["missing", "stale", "extra", "command", "peak", "exit", "wrong_id", "count",
                                  "changed_case", "written_count", "order", "report", "host"])
def test_no_match_from_unconfirmed_or_mismatched_native_evidence(what):
    hosts, log, text = result_for("surface", True)
    if what == "missing":
        log = ""
    if what == "stale":
        log += "\n" + log
    if what == "extra":
        log += "\n0 nodes to surface penetrations for contact 1"
    if what == "command":
        log = log.replace(check.CHECKS["surface"], check.CHECKS["nodes"])
    if what == "peak":
        log = log.replace("0.400000", "0.390000")
    if what == "exit":
        log = log.replace("exit", "")
    if what == "wrong_id":
        log = log.replace("for contact 1", "for contact 2")
    if what == "count":
        log = log.replace("10 nodes", "9 nodes")
    if what == "changed_case":
        log = log.replace(check.REPORT, "wrong.txt")
    if what == "written_count":
        log = log.replace("10 penetrating", "9 penetrating")
    if what == "order":
        log = "exit\n" + log.removesuffix("exit")
    if what == "report":
        text = None
    if what == "host":
        hosts[101] = .41
    with pytest.raises(ValueError):
        check.compare_native("surface", True, hosts, log, text)


@pytest.mark.parametrize("what", ["empty", "missing", "extra", "id", "duplicate", "bad_row", "sign", "side",
                                  "x", "y", "z", "infinity", "nan", "partial"])
def test_mismatched_node_vectors_are_rejected(what):
    hosts, log, text = result_for("surface", True)
    if what == "empty":
        text = ""
    if what == "missing":
        text = "\n".join(text.splitlines()[:-1])
    if what == "extra":
        text += "\n99 0 0 -.4"
    if what == "id":
        text = text.replace("101 ", "110 ")
    if what == "duplicate":
        text += "\n38 0 0 .4"
    if what == "bad_row":
        text = text.replace("101 ", "101.0 ")
    if what == "sign":
        text = text.replace("-0.400000", "0.400000", 1)
    if what == "side":
        text = text.replace("38 ", "37 ")
    if what in ("x", "y", "z", "nan", "infinity", "partial"):
        line, *rest = text.splitlines()
        vector = line.split()
        if what == "partial":
            vector.pop()
        elif what in ("nan", "infinity"):
            vector[-1] = what
        else:
            vector[" xyz".index(what)] = ".001"
        text = "\n".join([" ".join(vector), *rest])
    with pytest.raises(ValueError):
        check.compare_native("surface", True, hosts, log, text)


@pytest.mark.parametrize("what", ["no_marker", "stale_report", "peak", "dump"])
def test_zero_requires_explicit_native_confirmation(what):
    hosts, log, text = result_for("nodes", False)
    if what == "no_marker":
        log = log.replace("0 nodes to surface penetrations for contact 1", "")
    if what == "stale_report":
        text = ""
    if what == "peak":
        log += "\nLargest penetration. dist.: 0"
    if what == "dump":
        log += "\ninipene dump"
    with pytest.raises(ValueError):
        check.compare_native("nodes", False, hosts, log, text)


def test_partial_contact_coverage_is_not_treated_as_a_clear_gap():
    data = dict(method="keyword_triangle_gap", native_verified=False, read_only=True, units="model_coordinates",
                tolerance=check.TOLERANCE, not_checked=[{"keyword": "*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE_ID"}],
                coverage=dict(complete=False, status="missing"))
    result = dict(operation="check_model", status="succeeded", data=dict(contact_geometry=data, read_only=True))
    with pytest.raises(ValueError, match="coverage"):
        check.verify_host(Path("model.k"), result, "surface", False)


def test_replay_refuses_an_unreviewed_model_before_creating_a_job(tmp_path):
    model = tmp_path / "unknown.k"
    model.write_text("*KEYWORD\n*END\n", encoding="ascii")
    with pytest.raises(ValueError, match="Unreviewed"):
        check.native_case(None, tmp_path / "run", model, "nodes", False, {}, "4.13.0.1")
    assert not (tmp_path / "run").exists()
