"""Q06: compare a public rigid-body history to the state records, bypassing Binout.read."""

import asyncio
import csv
import hashlib
import os
import shutil
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect

INPUT = "bd61adee2b9ed07d6ed18cc192f9c7cf0234e0786aafe4d1be999d0a29523387"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


async def extract(work, profile):
    async with connect(work, profile) as session:
        return await call(session, profile, "extract_database", path=str(work / "binout"), database="rbdout",
                          component="global_dy", entity_ids=[2, 3, 4], units="model_length", time_units="model_time")


def read_states(source):
    lsda = pytest.importorskip("lasso.dyna.lsda_py3")
    reader = lsda.Lsda(str(source), "r")
    try:
        rows = []
        for name, state in reader.root.get("rbdout").children.items():
            if name == "metadata":
                continue
            time, = state.get(b"time").read()
            ids = tuple(state.get(b"ids").read())
            values = tuple(state.get(b"global_dy").read())
            assert ids == (2, 3, 4) and len(values) == 3
            rows.append((time, values))
        assert len(rows) == len({t for t, _ in rows}) == 10001
        return sorted(rows)
    finally:
        reader.close()


def test_data4collar_rbdout(tmp_path):
    path = os.environ.get("LSPP_COLLAR_V01_BINOUT")
    if not path:
        pytest.skip("Set LSPP_COLLAR_V01_BINOUT to the original Data4Collar V01-01 binout")
    source = Path(path)
    assert digest(source) == INPUT
    states = read_states(source)
    assert sum(v[1] != 0 for _, v in states) == 10000
    receipts = {}
    for profile in ("compact", "full"):
        work = tmp_path / profile
        work.mkdir()
        shutil.copyfile(source, work / "binout")
        reply = asyncio.run(extract(work, profile))
        assert reply["status"] == "succeeded" and len(reply["artifacts"]) == 1
        assert reply["data"]["ids"] == [2, 3, 4] and reply["data"]["row_count"] == 30003
        output, = (work / "jobs").glob("*/database.csv")
        assert output.parent.name == reply["job_id"]
        checksum = digest(output)
        assert checksum == reply["artifacts"][0]["sha256"] and digest(work / "binout") == INPUT
        receipts[reply["job_id"]] = checksum
        with output.open(newline="", encoding="utf-8") as f:
            rows = csv.reader(f)
            assert next(rows) == ["time", "entity_id", "global_dy"]
            for t, values in states:
                for ident, value in zip((2, 3, 4), values, strict=True):
                    a, b, c = next(rows)
                    assert (float(a), int(b), float(c)) == (t, ident, value)
            assert next(rows, None) is None
    assert len(receipts) == 2 and len(set(receipts.values())) == 1
    assert digest(source) == INPUT
