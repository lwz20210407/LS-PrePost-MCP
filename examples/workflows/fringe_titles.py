"""Check model and result captions of a completed fixed-layout fringe capture.

No renderer is launched. A blank source can only confirm the observed blank-title
placeholder. It cannot establish a named model or distinguish two untitled files.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import reading_family
from ls_prepost_mcp.fringe_image import (
    _ALPHABET,
    _CELLS,
    decode_title,
    match_title,
    verify_titles,
)
from ls_prepost_mcp.fringe_validation import digest, require

__all__ = [
    "_ALPHABET",
    "_CELLS",
    "decode_title",
    "match_title",
    "verify_titles",
    "check",
]


def check(source, summary):
    report = json.loads(summary.read_bytes())
    require(report["status"] == "succeeded", "Require a completed fringe job")
    job = report["jobs"]["render"]
    require(re.fullmatch("[0-9a-f]{32}", job), "Unexpected render ID")
    folder = summary.resolve(strict=True).parent / "work" / "jobs" / job
    record = json.loads((folder / "job.json").read_bytes())
    version = record["process"]["capabilities"]["file_version"]
    require(record["status"] == "succeeded" and job == record["job_id"] and report["file_version"] == version,
            "Wrong job or renderer version")
    png, script = folder / "fringe.png", folder / "field.scl"
    require(png.resolve(strict=True) == png and script.resolve(strict=True) == script
            and digest(png) == report["sha256"][png.name], "Modified or redirected image")
    with reading_family(source, guard=root_guard((source.absolute().parent,))) as reader:
        files = sorted((Path(r["path"]).name, r["sha256"]) for r in reader.snapshot.records)
        fingerprint = hashlib.sha256("".join(f"{k}\t{v}\n" for k, v in files).encode()).hexdigest()
        require(fingerprint == report["family_sha256"], "Wrong source result family")
        db = reader.open(state_array_filter=["timesteps"])
        require(1 <= report["state"] <= len(db.arrays["timesteps"])
                and float(db.arrays["timesteps"][report["state"]-1]) == report["time"], "Wrong frame")
        family = "node" if "vector" in report else report.get("family", "solid")
        labels, image = verify_titles(db.header, png, version, report.get("quantity", "von_mises"),
                                      report["state"], family, script.read_text(encoding="utf8"))
    require(image == report["image"] and digest(png) == report["sha256"][png.name], "Changed image readback")
    return dict(**labels, file_version=version, family_sha256=fingerprint, state=report["state"],
                png_sha256=report["sha256"][png.name])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    print(json.dumps(check(**vars(parser.parse_args())), indent=2, allow_nan=False))
