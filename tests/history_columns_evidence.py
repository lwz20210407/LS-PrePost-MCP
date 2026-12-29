"""Check D87 readers and recover the exact D81 and pre-validation field modules."""
import hashlib
import subprocess
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HISTORY = "src/ls_prepost_mcp/history_tools.py"
TABLES = "src/ls_prepost_mcp/native_results.py"
PRIOR = {
    HISTORY: "3ca18336400d3408e45ace0054a4c9d3a2b1ad77da671d194213503521410c56",
    TABLES: "9f13bca80de15c917f2ac99d4da11f6c6c06c5f979558307bc4c38709f707b0c",
}
D81 = {
    HISTORY: "c4b860ce219ccb104e5559c8373a7a4462c94635b384047205b244fd87f58465",
    TABLES: "902241b7f15d95806bb368a5c6670853baba3f2a6c0c47f46a7b606d0f8fc3f6",
    "src/ls_prepost_mcp/native_field_table.py": "a682a259e2000b1fa1ad37f615423e94a9abd71caaa0ddaefa7608dc1aa6afea",
    "src/ls_prepost_mcp/native_numbers.py": "6a8984a9b9755c3b7e65808fa01466d77102972845fe5f6cbae988caa2522873",
}

FIELD_TABLE = "src/ls_prepost_mcp/native_field_table.py"
CURRENT = {
    **D81,
    TABLES: "059bb2bda5ab9f10fc628c5b7d209199ba604db60e2c7989f5dd7eeff4a63c23",
    FIELD_TABLE: "f36cf9b57c10700c31defa53ca045f10d914e6e652b7087eb13a9066c6984408",
}


@lru_cache(maxsize=4)
def archived_reader(head, key):
    assert head in {"76d4aff0815fcca9292c0b0eeda88cc1c5389560", "3a93695b9f555e932be12f6c6b3823470ad19f55"}
    assert key in {TABLES, FIELD_TABLE}
    blob = subprocess.check_output(["git", "show", head + ":" + key], cwd=ROOT)
    assert hashlib.sha256(blob).hexdigest() == D81[key], key
    return blob


def check_field_reader(head, key, measured):
    assert D81[key] == measured
    assert hashlib.sha256(archived_reader(head, key)).hexdigest() == measured
    current = (ROOT / key).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(current).hexdigest() == CURRENT[key], key


def check_history_source(path, measured):
    name = (ROOT / path).relative_to(ROOT).as_posix()
    assert name in PRIOR and PRIOR[name] == measured, name
    files = {}
    for key, value in CURRENT.items():
        files[key] = (ROOT / key).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(files[key]).hexdigest() == value, key
    # The D87 exception applies only to confirmed deleted IDs. Never reconstruct
    # measurements from a reader with different nonfinite-value handling.
    for key in (TABLES, FIELD_TABLE):
        files[key] = archived_reader("76d4aff0815fcca9292c0b0eeda88cc1c5389560", key)
    raw = files[name].replace(b"from .native_field_table import read_native_fields\n", b"")
    if name == HISTORY:
        raw = raw.replace(b"_csv_curve(service, result, field)", b"_csv_curve(service, result)")
        raw = raw.replace(b"read_native_fields(stream, [field])", b"list(csv.DictReader(stream))")
        start = raw.index(b"    if domain in lb.FAMILIES and not beam:\n")
        end = raw.index(b"    if beam:\n", start)
        raw = raw[:start] + raw[end:]
    else:
        raw = raw.replace(b"read_native_fields(f, fields)", b"list(csv.DictReader(f))")
    assert hashlib.sha256(raw).hexdigest() == measured, name
