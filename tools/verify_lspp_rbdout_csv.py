"""Independent Decimal/token check of eight registered LS-PrePost CSV exports.

Parser-only evidence, never native RBDOUT or public Service evidence. This tool
does not download, copy source contents, run a vendor SDK, or infer physical IDs.
Run only at the expected clean commit with an explicit host lease. Local reports
contain metadata and counts; source rows are never written into the repository.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import stat
import subprocess
from contextlib import closing
from decimal import Decimal
from pathlib import Path

SOURCE_SET = "zenodo__21476569/extracted"
CASES = (
    "c1_v1.89_rbdout_All.csv", "c2_v1.89_rbdout_All.csv", "c3_v1.89_rbdout_All.csv",
    "c4_v1.89_rbdout_All.csv", "c5_2.5_rbdout_All.csv", "c5_3.66_rbdout_All.csv",
    "c5_v1.89_rbdout_All.csv", "c6_v1.89_rbdout_All.csv",
)
DEFAULT_CASES = (CASES[0], CASES[4])
MAX_BYTES = 256 * 1024 * 1024
MAX_METADATA_BYTES = 16 * 1024 * 1024
MAX_RECORD_CHARS = 16_384
MAX_ROWS = 1_000_000
NATIVE_STUB_SET = "jascott4427__PILLARS-LSDyna/Bolt_B_Explicit"
NATIVE_STUB_SHA256 = "d594c949c6e6c9b3de4ba813af76c879f19efe68eeced39d3b1413e883009764"
# Independent explicit oracle: never import production label mappings/patterns.
FIELDS = (
    ("x_coordinate", "X-coord"), ("y_coordinate", "Y-coord"), ("z_coordinate", "Z-coord"),
    ("x_displacement", "X-displ"), ("y_displacement", "Y-displ"), ("z_displacement", "Z-displ"),
    ("x_rotation_displacement", "Xrot-displ"), ("y_rotation_displacement", "Yrot-displ"),
    ("z_rotation_displacement", "Zrot-displ"), ("resultant_displacement", "Res. Displ"),
    ("resultant_rotation_displacement", "Res. Rot-displ"),
    ("x_velocity", "X-vel"), ("y_velocity", "Y-vel"), ("z_velocity", "Z-vel"),
    ("x_rotation_velocity", "Xrot-vel"), ("y_rotation_velocity", "Yrot-vel"),
    ("z_rotation_velocity", "Zrot-vel"), ("resultant_velocity", "Res. Vel"),
    ("resultant_rotation_velocity", "Res. Rot-vel"),
    ("x_acceleration", "X-accel"), ("y_acceleration", "Y-accel"), ("z_acceleration", "Z-accel"),
    ("x_rotation_acceleration", "X-rot-accel"), ("y_rotation_acceleration", "Y-rot-accel"),
    ("z_rotation_acceleration", "Z-rot-accel"), ("resultant_acceleration", "Res. Accel"),
    ("resultant_rotation_acceleration", "Res. Rot-Accel"),
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def sha(path, *, max_bytes=None):
    """Hash a finite source/metadata budget, including growth after pathname stat."""
    max_bytes = MAX_BYTES if max_bytes is None else max_bytes
    require(type(max_bytes) is int and max_bytes > 0, "hash budget must be positive")
    require(path.stat().st_size <= max_bytes, "source exceeds its input-size bound before hashing")
    digest, total = hashlib.sha256(), 0
    with path.open("rb") as stream:
        while block := stream.read(min(1024 * 1024, max_bytes - total + 1)):
            total += len(block)
            require(total <= max_bytes, "source exceeds its input-size bound while hashing")
            digest.update(block)
    return digest.hexdigest()


def load_catalog(path):
    """Metadata is bounded separately; never read a growing catalog without a cap."""
    require(path.stat().st_size <= MAX_METADATA_BYTES, "catalog exceeds its metadata-size bound")
    with path.open("rb") as stream:
        raw = stream.read(MAX_METADATA_BYTES + 1)
    require(len(raw) <= MAX_METADATA_BYTES, "catalog exceeds its metadata-size bound while reading")
    return json.loads(raw.decode("utf-8"))


def source_stat(path):
    info = path.stat()
    return dict(size=info.st_size, mtime_ns=info.st_mtime_ns, ctime_ns=info.st_ctime_ns,
                device=info.st_dev, inode=info.st_ino)


def plain_member(root, relative):
    """Resolve a registered path without following any source link or junction."""
    root = root.absolute()
    relative = Path(relative)
    require(not relative.is_absolute() and ".." not in relative.parts, "unsafe registered source path")
    candidate = root / relative
    for part in (candidate, *candidate.parents):
        info = part.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400, "source link/junction is unsupported")
    require(candidate.resolve().is_relative_to(root.resolve()), "source escaped the corpus root")
    return candidate


def namespace(directory):
    """Only the exact source parent; never recursively scan the public corpus."""
    result = []
    with os.scandir(directory) as entries:
        for entry in entries:
            info = entry.stat(follow_symlinks=False)
            result.append((entry.name, stat.S_IFMT(info.st_mode), info.st_size, info.st_mtime_ns,
                           info.st_ctime_ns, info.st_dev, info.st_ino))
    return sorted(result)


def snapshot(source, *, max_bytes=None):
    return dict(sha256=sha(source, max_bytes=max_bytes), stat=source_stat(source), namespace=namespace(source.parent))


def literal_reference(path):
    """Read CSV/Decimal independently, retaining source row order and line numbers."""
    from ls_prepost_mcp.domain.results.ascii_records import bounded_lines

    def scalar(token):
        normalized = token.strip().replace("D", "E").replace("d", "e")
        require(bool(normalized) and all(char in "+-0123456789.eE" for char in normalized),
                "unsupported reference numeric token")
        exact = Decimal(normalized)
        value = float(exact)
        require(exact.is_finite() and math.isfinite(value), "nonfinite reference scalar")
        require(value != 0 or exact == 0, "reference scalar underflows float64")
        return exact, value

    require(path.stat().st_size <= MAX_BYTES, "reference input exceeds its byte budget")

    def records():
        for line_number, line in enumerate(bounded_lines(path, max_record_chars=MAX_RECORD_CHARS,
                max_bytes=MAX_BYTES, encoding="utf-8-sig", errors="strict"), 1):
            require(line_number <= MAX_ROWS + 2, "reference exceeds its physical-record budget")
            yield line

    with closing(records()) as stream:
        rows = csv.reader(stream, strict=True)
        first = next(rows)
        title = None
        if first[0] not in ("time", "Time"):
            require(len(first) == 1 and bool(first[0]), "unsupported reference title")
            title, first = first[0], next(rows)
        header_line = rows.line_num
        trailing = title is not None

        def fields(row):
            require(len(row) == (29 if trailing else 28), "reference column count differs")
            if trailing:
                require(row[-1] == "", "reference final field is not empty")
                row = row[:-1]
            return row

        header = fields(first)
        require(header[0] in ("time", "Time"), "reference time label differs")
        printed = [cell.partition(" ") for cell in header[1:]]
        require(all(token and token.isascii() and token.isdigit() and separator == " "
                    for token, separator, _ in printed), "invalid reference export token")
        require(len({token for token, _, _ in printed}) == 1, "mixed reference export tokens")
        require([label for _, _, label in printed] == [label for _, label in FIELDS],
                "reference header label/order differs")
        times, values, data_lines, exact_times = [], [], [], []
        for row in rows:
            require(len(values) < MAX_ROWS, "reference exceeds its data-row budget")
            raw = fields(row)
            scalars = [scalar(token) for token in raw]
            exact_times.append(scalars[0][0])
            times.append(scalars[0][1])
            values.append([value for _, value in scalars[1:]])
            data_lines.append(rows.line_num)
    require(bool(times), "empty reference export")
    require(all(b >= a for a, b in zip(exact_times, exact_times[1:])), "reference times decrease")
    return dict(times=times, values=values, title=title, header=header, header_line=header_line,
                data_lines=data_lines, printed_token=printed[0][0],
                duplicate_time_count=sum(b == a for a, b in zip(exact_times, exact_times[1:])))


def verify_case(corpus, catalog, case):
    """Check every stored column against independent tokens, guarding exact input."""
    from ls_prepost_mcp.domain.results import lspp_rbdout_csv

    require(case in CASES, "case is not an explicitly registered export")
    groups = [group for group in catalog["result_sets"] if group["path"] == SOURCE_SET]
    require(len(groups) == 1, "expected exactly one registered source set")
    members = [member for member in groups[0]["files"] if member["name"] == case]
    require(len(members) == 1 and members[0]["kind"] == "lspp_csv_export:rbdout",
            "registered member is not an LS-PrePost RBDOUT CSV export")
    member = members[0]
    require(0 < member["size"] <= MAX_BYTES, "registered source exceeds reference budget")
    relative = Path(SOURCE_SET) / case
    source = plain_member(corpus / "public-results", relative)
    require(source.stat().st_size == member["size"], "actual source size differs from registered source")
    before = snapshot(source, max_bytes=member["size"])
    require(before["sha256"] == member["sha256"] and before["stat"]["size"] == member["size"],
            "registered source hash/size differs")
    curves = []
    try:
        expected = literal_reference(source)
        for index, (component, _) in enumerate(FIELDS):
            data = lspp_rbdout_csv.read(source, component)
            require(data["backend"] == "ls-prepost-csv-export"
                    and data["source_kind"] == "lspp_csv_export" and data["source_format"] == "rbdout",
                    "source format/type was misrepresented")
            require(data["ids"] is None and data["repeated_times_dropped"] == 0, "unexpected identity/deduplication")
            require(data["time"] == expected["times"], "time values/order differ")
            require(data["values"] == [[row[index]] for row in expected["values"]], "stored values/order differ")
            require(all(type(value) is float for row in data["values"] for value in row), "values are not float64")
            require(data["source_column_names"] == dict(time=[expected["header"][0]], id=[],
                                                        value=[expected["header"][index+1]],
                                                        all_values=expected["header"][1:]), "source labels differ")
            meta = data["entity_metadata"]
            require(meta["printed_export_entity_token"] == expected["printed_token"]
                    and meta["id_mapping"] == "mapping_unknown" and meta["entity_kind"] == "unknown",
                    "export token was turned into an identity")
            require(meta["export_title"] == expected["title"]
                    and meta["source_header_line_number"] == expected["header_line"], "source framing differs")
            require(meta["source_data_line_numbers"] == expected["data_lines"]
                    and meta["sample_indices_1based"] == list(range(1, len(expected["times"])+1)),
                    "source sample identity differs")
            require(meta["duplicate_time_count"] == expected["duplicate_time_count"]
                    == data["duplicate_time_count"], "duplicate time count differs")
            require(meta["component_index"] == index and meta["validity"] == "raw_unmasked"
                    and not meta["alive_mask_available"] and meta["deletion_validity"] == "unknown",
                    "component/validity metadata differs")
            require("basis unknown" in meta["frame"] and "caller must declare" in meta["units"]
                    and "degrees or radians" in meta["angular_units"], "unknown units/frame metadata lost")
            curves.append(dict(component=component, compared_values=len(expected["values"]), exact=True,
                               nonzero_values=sum(row[index] != 0 for row in expected["values"])))
    finally:
        try:
            after = snapshot(source, max_bytes=member["size"])
        except (AssertionError, OSError, ValueError) as error:
            raise AssertionError("source bytes/stat/parent namespace changed during verification") from error
        require(before == after, "source bytes/stat/parent namespace changed during verification")
    return dict(member=relative.as_posix(), source_format="lspp_csv_export:rbdout", reader_mode="parser",
                sha256=before["sha256"], source_sha256_after=after["sha256"], size_bytes=before["stat"]["size"],
                source_stat_before=before["stat"], source_stat_after=after["stat"], source_unchanged=True,
                source_namespace_sha256=hashlib.sha256(json.dumps(before["namespace"]).encode()).hexdigest(),
                source_namespace_entries=len(before["namespace"]), source_directory_unchanged=True,
                rows=len(expected["times"]), printed_export_entity_token=expected["printed_token"],
                id_mapping="mapping_unknown", duplicate_time_count=expected["duplicate_time_count"],
                has_title=expected["title"] is not None, curves=curves, native_executed=False)


def git_identity():
    root = Path(__file__).resolve().parents[1]

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True, timeout=15).strip()

    status = git("status", "--porcelain=v1", "--untracked-files=all").splitlines()
    # Bind the entire tracked Python implementation, without an index/search build.
    sources = git("ls-files", "src/*.py", "src/**/*.py", "tools/verify_lspp_rbdout_csv.py").splitlines()
    return dict(head=git("rev-parse", "HEAD"), tree=git("rev-parse", "HEAD^{tree}"), dirty=bool(status),
                status=status, source_sha256={relative: sha(root / relative, max_bytes=MAX_METADATA_BYTES)
                                             for relative in sources})


def verify_native_stub(corpus, catalog):
    """An explicit negative case, never positive coverage of native ASCII RBDOUT."""
    from ls_prepost_mcp.domain.results import lspp_rbdout_csv
    from ls_prepost_mcp.domain.results.lasso_backend import ResultsError

    groups = [group for group in catalog["result_sets"] if group["path"] == NATIVE_STUB_SET]
    require(len(groups) == 1, "native stub source set is not uniquely registered")
    members = [member for member in groups[0]["files"] if member["name"] == "rbdout"]
    require(len(members) == 1 and members[0]["kind"] == "ascii:rbdout"
            and members[0]["size"] == 146 and members[0]["sha256"] == NATIVE_STUB_SHA256,
            "negative native stub registration differs")
    source = plain_member(corpus / "public-results", Path(NATIVE_STUB_SET) / "rbdout")
    require(source.stat().st_size == 146, "actual native stub size differs")
    before = snapshot(source, max_bytes=146)
    require(before["sha256"] == NATIVE_STUB_SHA256 and before["stat"]["size"] == 146,
            "negative native stub bytes differ")
    rejected = False
    try:
        try:
            lspp_rbdout_csv.read(source, "x_coordinate")
        except ResultsError as error:
            rejected = True
            reason = str(error)
        require(rejected, "native ASCII RBDOUT stub was incorrectly admitted as an export")
    finally:
        after = snapshot(source, max_bytes=146)
        require(before == after, "negative native stub source changed")
    return dict(member=f"{NATIVE_STUB_SET}/rbdout", source_format="ascii:rbdout", size_bytes=146,
                sha256=before["sha256"], source_sha256_after=after["sha256"], rejected=True,
                reason=reason, native_parser_supported=False, source_unchanged=True,
                source_stat_before=before["stat"], source_stat_after=after["stat"],
                source_namespace_sha256=hashlib.sha256(json.dumps(before["namespace"]).encode()).hexdigest(),
                source_namespace_entries=len(before["namespace"]), source_directory_unchanged=True,
                native_executed=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True, help="Parent of public-results/manifest.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cases", nargs="+", choices=CASES, default=DEFAULT_CASES)
    parser.add_argument("--expect-head", required=True)
    parser.add_argument("--lease", required=True, help="Explicit host authorization/scope, recorded verbatim")
    parser.add_argument("--reject-native-stub", action="store_true",
                        help="Also check the one registered 146-byte native RBDOUT stub is rejected")
    args = parser.parse_args()
    corpus, output = args.corpus.absolute(), args.output.absolute()
    if output.exists() or output.resolve().is_relative_to(corpus.resolve()):
        parser.error("--output must be fresh and outside the read-only corpus")
    if len(args.cases) != len(set(args.cases)):
        parser.error("--cases must not contain duplicates")
    before = git_identity()
    if before["dirty"] or before["head"] != args.expect_head:
        parser.error("verification requires the exact expected clean Git head")
    catalog_path = plain_member(corpus, "public-results/manifest.json")
    catalog_before = dict(sha256=sha(catalog_path, max_bytes=MAX_METADATA_BYTES), stat=source_stat(catalog_path))
    catalog = load_catalog(catalog_path)
    output.mkdir(parents=True)
    cases = []
    for case in args.cases:
        cases.append(verify_case(corpus, catalog, case))
        print(case, "verified", flush=True)
    negative_cases = [verify_native_stub(corpus, catalog)] if args.reject_native_stub else []
    after = git_identity()
    require(before == after, "repository identity/source bytes changed during verification")
    catalog_after = dict(sha256=sha(catalog_path, max_bytes=MAX_METADATA_BYTES), stat=source_stat(catalog_path))
    require(catalog_before == catalog_after, "source manifest changed during verification")
    report = dict(cases=cases, negative_cases=negative_cases,
                  repository_before=before, repository_after=after, lease=args.lease,
                  catalog_before=catalog_before, catalog_after=catalog_after, native_executed=False,
                  scope="Parser-only literal CSV export token comparison; no Service or native L2 evidence",
                  synthetic_boundaries="Equal-time row preservation tested only by handwritten synthetic inputs")
    (output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(dict(cases=len(cases), reader="parser",
                         compared_values=sum(curve["compared_values"] for item in cases for curve in item["curves"]))))


if __name__ == "__main__":
    main()
