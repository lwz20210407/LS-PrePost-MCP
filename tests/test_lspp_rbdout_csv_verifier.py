"""Synthetic-only tests of the independent CSV oracle and preservation guards."""
import json
import os
import sys

import pytest

from ls_prepost_mcp.domain.results import lspp_rbdout_csv as reader
from tests.test_lspp_rbdout_csv_parser import FIRST, HEADER, TEXT, titled
from tools import verify_lspp_rbdout_csv as verifier


def test_git_provenance_commands_have_a_finite_timeout(monkeypatch):
    commands = []

    def git(arguments, *, cwd, text, timeout):
        assert text and timeout == 15 and cwd.is_dir()
        commands.append(arguments)
        if arguments[1] in {"status", "ls-files"}:
            return ""
        return "f" * 40

    monkeypatch.setattr(verifier.subprocess, "check_output", git)
    identity = verifier.git_identity()
    assert len(commands) == 4 and identity["dirty"] is False
    assert identity["head"] == identity["tree"] == "f" * 40


def corpus(tmp_path, text=TEXT):
    root = tmp_path / "corpus"
    member = root / "public-results" / verifier.SOURCE_SET / verifier.CASES[0]
    member.parent.mkdir(parents=True)
    member.write_text(text, encoding="utf8")
    catalog = dict(result_sets=[dict(path=verifier.SOURCE_SET, files=[dict(
        name=verifier.CASES[0], kind="lspp_csv_export:rbdout", size=member.stat().st_size,
        sha256=verifier.sha(member))])])
    (root / "public-results/manifest.json").write_text(json.dumps(catalog), encoding="utf8")
    return root, catalog, member


@pytest.mark.parametrize("with_title", [False, True])
def test_independent_literal_reference_and_all_component_checks(tmp_path, with_title):
    root, catalog, member = corpus(tmp_path, titled() if with_title else TEXT)
    expected = verifier.literal_reference(member)
    assert expected["times"] == [0., 0., 2.] and expected["duplicate_time_count"] == 1
    assert expected["values"][0] == [1., -2., 0., 4., -5., 6., -7., 8., -9., 110., -111.,
                                      12., -13., 14., -15., 16., -17., 118., -119., 20., -21., 22.,
                                      -23., 24., -25., 126., -127.]
    before = verifier.snapshot(member)
    report = verifier.verify_case(root, catalog, verifier.CASES[0])
    assert report["reader_mode"] == "parser" and not report["native_executed"]
    assert report["rows"] == 3 and report["duplicate_time_count"] == 1
    assert len(report["curves"]) == 27 and sum(curve["compared_values"] for curve in report["curves"]) == 81
    assert report["printed_export_entity_token"] == "90" and report["id_mapping"] == "mapping_unknown"
    assert report["source_unchanged"] and report["source_directory_unchanged"]
    assert report["source_stat_before"] == report["source_stat_after"] and verifier.snapshot(member) == before


def test_oracle_is_independent_of_production_alias_table_and_numbers(tmp_path, monkeypatch):
    root, catalog, member = corpus(tmp_path)
    monkeypatch.setitem(reader.COMPONENTS, "x_coordinate", "wrong production label")
    expected = verifier.literal_reference(member)
    assert expected["header"][1] == "90 X-coord" and expected["values"][0][0] == 1.
    with pytest.raises(ValueError, match="header label or order"):
        verifier.verify_case(root, catalog, verifier.CASES[0])


@pytest.mark.parametrize("bad", ["numeric", "identity", "source_labels", "line_numbers", "duplicates", "frame"])
def test_verifier_rejects_incorrect_production_results(tmp_path, monkeypatch, bad):
    root, catalog, _ = corpus(tmp_path)
    original = reader.read

    def damaged(path, component):
        data = original(path, component)
        if bad == "numeric":
            data["values"][0][0] += 1
        elif bad == "identity":
            data["ids"] = [90]
        elif bad == "source_labels":
            data["source_column_names"]["value"] = ["wrong"]
        elif bad == "line_numbers":
            data["entity_metadata"]["source_data_line_numbers"] = [1, 2, 3]
        elif bad == "duplicates":
            data["duplicate_time_count"] = 0
        else:
            data["entity_metadata"]["frame"] = "global"
        return data

    monkeypatch.setattr(reader, "read", damaged)
    with pytest.raises(AssertionError):
        verifier.verify_case(root, catalog, verifier.CASES[0])


@pytest.mark.parametrize("mutation", ["bytes", "stat", "namespace"])
def test_source_bytes_stat_and_exact_parent_namespace_are_guarded(tmp_path, monkeypatch, mutation):
    root, catalog, member = corpus(tmp_path)
    original = reader.read
    calls = 0

    def changed(path, component):
        nonlocal calls
        data = original(path, component)
        calls += 1
        if calls == 27:
            if mutation == "bytes":
                member.write_bytes(member.read_bytes()+b"\n")
            elif mutation == "stat":
                info = member.stat()
                os.utime(member, ns=(info.st_atime_ns, info.st_mtime_ns+10_000_000))
            else:
                (member.parent / "new-unexpected-entry").write_text("test", encoding="utf8")
        return data

    monkeypatch.setattr(reader, "read", changed)
    with pytest.raises(AssertionError, match="source bytes/stat/parent namespace changed"):
        verifier.verify_case(root, catalog, verifier.CASES[0])


@pytest.mark.parametrize("bad", ["hash", "size", "kind", "case"])
def test_unregistered_or_changed_inputs_fail_before_positive_comparison(tmp_path, bad):
    root, catalog, _ = corpus(tmp_path)
    member = catalog["result_sets"][0]["files"][0]
    if bad == "hash":
        member["sha256"] = "0"*64
    elif bad == "size":
        member["size"] += 1
    elif bad == "kind":
        member["kind"] = "ascii:rbdout"
    with pytest.raises(AssertionError):
        verifier.verify_case(root, catalog, "anything.csv" if bad == "case" else verifier.CASES[0])


@pytest.mark.parametrize("broken", [HEADER.replace("90 Xrot-displ", "90 X-rotation"),
                                     HEADER.replace("90 Xrot-displ", "91 Xrot-displ"),
                                     HEADER.rsplit(",", 1)[0],
                                     HEADER+",extra"])
def test_oracle_checks_literal_labels_tokens_and_column_count(tmp_path, broken):
    _, _, member = corpus(tmp_path, broken+"\n"+FIRST+"\n")
    with pytest.raises(AssertionError):
        verifier.literal_reference(member)


def test_source_path_cannot_escape_registered_corpus(tmp_path):
    with pytest.raises(AssertionError, match="unsafe registered"):
        verifier.plain_member(tmp_path, "../outside.csv")


def cli(monkeypatch, root, output, head="a"*40):
    monkeypatch.setattr(sys, "argv", ["verify", "--corpus", str(root), "--output", str(output),
                                     "--expect-head", head, "--lease", "synthetic-unit-test",
                                     "--cases", verifier.CASES[0]])


def test_main_records_actual_bound_identity_and_only_metadata_report(tmp_path, monkeypatch):
    root, _, _ = corpus(tmp_path)
    output = tmp_path / "report"
    identity = dict(head="a"*40, tree="b"*40, dirty=False, status=[], source_sha256={"synthetic.py": "c"*64})
    monkeypatch.setattr(verifier, "git_identity", lambda: identity)
    cli(monkeypatch, root, output)
    verifier.main()
    report = json.loads((output / "report.json").read_text(encoding="utf8"))
    assert report["repository_before"] == report["repository_after"] == identity
    assert report["catalog_before"] == report["catalog_after"]
    assert report["lease"] == "synthetic-unit-test" and not report["native_executed"]
    assert report["negative_cases"] == [] and "Parser-only" in report["scope"]
    assert "Equal-time" in report["synthetic_boundaries"]
    assert "values" not in report["cases"][0] and "times" not in report["cases"][0]


@pytest.mark.parametrize("bad", ["dirty", "wrong_head"])
def test_main_refuses_wip_or_unexpected_head_before_creating_output(tmp_path, monkeypatch, bad):
    root, _, _ = corpus(tmp_path)
    output = tmp_path / "report"
    identity = dict(head="b"*40 if bad == "wrong_head" else "a"*40, dirty=bad == "dirty")
    monkeypatch.setattr(verifier, "git_identity", lambda: identity)
    cli(monkeypatch, root, output)
    with pytest.raises(SystemExit) as error:
        verifier.main()
    assert error.value.code == 2 and not output.exists()


def test_main_cannot_write_report_inside_read_only_corpus(tmp_path, monkeypatch):
    root, _, _ = corpus(tmp_path)
    output = root / "report"
    cli(monkeypatch, root, output)
    with pytest.raises(SystemExit) as error:
        verifier.main()
    assert error.value.code == 2 and not output.exists()


def test_catalog_changes_during_comparison_cannot_be_reported_as_success(tmp_path, monkeypatch):
    root, _, _ = corpus(tmp_path)
    output = tmp_path / "report"
    monkeypatch.setattr(verifier, "git_identity", lambda: dict(head="a"*40, dirty=False))

    def changed(*args):
        with (root / "public-results/manifest.json").open("a", encoding="utf8") as stream:
            stream.write("\n")
        return {}

    monkeypatch.setattr(verifier, "verify_case", changed)
    cli(monkeypatch, root, output)
    with pytest.raises(AssertionError, match="manifest changed"):
        verifier.main()
    assert not (output / "report.json").exists()


def native_stub(tmp_path, monkeypatch):
    root = tmp_path / "corpus"
    member = root / "public-results" / verifier.NATIVE_STUB_SET / "rbdout"
    member.parent.mkdir(parents=True)
    member.write_bytes(b"Self-authored native-like RBDOUT title; no complete CSV table\n".ljust(146, b" "))
    digest = verifier.sha(member)
    monkeypatch.setattr(verifier, "NATIVE_STUB_SHA256", digest)
    catalog = dict(result_sets=[dict(path=verifier.NATIVE_STUB_SET, files=[dict(
        name="rbdout", kind="ascii:rbdout", size=146, sha256=digest)])])
    return root, catalog, member


def test_native_stub_is_a_guarded_negative_not_native_parser_coverage(tmp_path, monkeypatch):
    root, catalog, member = native_stub(tmp_path, monkeypatch)
    before = verifier.snapshot(member)
    report = verifier.verify_native_stub(root, catalog)
    assert report["rejected"] and report["source_format"] == "ascii:rbdout"
    assert not report["native_parser_supported"] and not report["native_executed"]
    assert report["source_unchanged"] and report["source_directory_unchanged"]
    assert verifier.snapshot(member) == before


def test_native_stub_wrongly_accepted_by_reader_cannot_pass_negative_verification(tmp_path, monkeypatch):
    root, catalog, _ = native_stub(tmp_path, monkeypatch)
    monkeypatch.setattr(reader, "read", lambda *args: {})
    with pytest.raises(AssertionError, match="incorrectly admitted"):
        verifier.verify_native_stub(root, catalog)
