"""Check model and result captions of a completed fixed-layout fringe capture.

No renderer is launched. A blank source can only confirm the observed blank-title
placeholder. It cannot establish a named model or distinguish two untitled files.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from examples.workflows.fringe_readback import read_fringe
from examples.workflows.solid_fringe import digest, require
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import reading_family
from ls_prepost_mcp.fringe_presentation import result_name

# SHA-256 prefixes of entire 40-by-21 RGB title cells including antialiasing.
# Public captures cover only these glyphs. Do not guess or discard unknown ink.
_ALPHABET = " 05BCPTabcdegijlnoprtuy"
_CELLS = (
    dict(zip((
        "fc230ce5ec811400 910ad837589c59e3 ec671b4f398aaa99 f104bae370bc7b49 2ce15c8b3bc82b38 "
        "91892b03da56e986 b9374f8866776900 4d26ca188b2584c6 3839899561008d38 c2b389a60a69cfd8 "
        "a82c60ac849b79af b09f00f05ca2ae54 4369f4b83e9f73a1 b833fbf9425d957d 85df624f5d52b22d "
        "2d30c6a6abb22df2 5621ad6958a27f70 dfb13a0fc56e6078 d3c9b37ea5a3c9e7 e3e0c85a340f438f "
        "721894f100b7816e 0b0477039ff650e2 b507d29b37a0145a"
    ).split(), _ALPHABET, strict=True)),
    dict(zip((
        "fc230ce5ec811400 ff0015acec0acffc a46ef973c68625cc b196fd54adea3661 9c43dc16f7447917 "
        "a2d4370ee04c4f5e ae99826649d6aabd ba34ce533b3aa2e1 410c35f9b70bb295 5c9b02bed020560b "
        "e0434186be43fef5 11bd76b1d857155a aac6f76f805ac7fd bdbbe3d5b99e67c4 bf3aa04e895140b6 "
        "1bd303e78291c7d4 70813f70e38cd3d9 dc08b6015b4a698b ed8adbd743185c14 eac89394b3ee1814 "
        "42f7b9a4930d5b96 df3d28e9b0102d95 77217b70600fc15c"
    ).split(), _ALPHABET, strict=True)),
    dict(zip((
        "ed9de4ae9b694c56 3b827e17a11d8f03 ae440f2d9164393c 81f28b3416a4d67c 9c22444a93864248 "
        "79feb8636b075029 7439ece51c29b96e d56543f6ec348d58 b2fcb274e611e897 586a0603014901e9 "
        "c57da43794df6f80 058c0cbc4d191009 d03db49b69296b9c 2fa5eb491de80144 6b6f8f50a3f4ef69 "
        "5a25a1a85cfa9077 0937d5f575657ba0 f4993e31cf08dcb2 1025034771615210 992cee198b9d5f7e "
        "2026134e28ea66c3 84128295b8574f57 cb95f359b59b5c54"
    ).split(), _ALPHABET, strict=True)),
)


def decode_title(rgb, file_version):
    require(re.fullmatch(r"4\.1[0-3]\.0\.1", file_version), "Unsupported capture profile")
    profile = min(int(file_version.split(".")[1])-10, 2)
    require(rgb.shape == (2550, 3300, 3) and rgb.dtype == np.uint8, "Unsupported RGB profile")
    margin = rgb[6:46, 19:40]
    require(_CELLS[profile].get(hashlib.sha256(margin.tobytes()).hexdigest()[:16]) == " "
            and np.array_equal(margin, rgb[6:46, 1552:1573]), "Unknown title background or overlap")
    box = rgb[6:46, 40:1552]
    if np.all(box == (252 if profile == 0 else 0)):
        return None
    text = []
    for cell in box.reshape(40, 72, 21, 3).transpose(1, 0, 2, 3):
        key = hashlib.sha256(cell.tobytes()).hexdigest()[:16]
        require(key in _CELLS[profile], f"Unknown model-title glyph at cell {len(text)+1}")
        text.append(_CELLS[profile][key])
    title = "".join(text).rstrip(" ")
    require(title, "Missing model title and placeholder")
    return title


def match_title(header, observed):
    primary, secondary = header.title, header.title2
    require(isinstance(primary, str) and isinstance(secondary, str)
            and primary.rstrip(" ") == secondary.rstrip(" "), "Inconsistent or truncated model titles")
    title = primary.rstrip(" ")
    require(len(title) <= 72 and all(x in _ALPHABET for x in title), "Unsupported source title")
    require((title and observed == title) or (not title and observed is None),
            "Image and D3plot model titles differ")
    return dict(status="named" if title else "empty_source_placeholder", source=title, observed=observed)


def verify_titles(header, png, file_version, quantity, state, family, scl, *, avg_opt=0):
    require(family in ("solid", "shell", "node") and type(state) is int and state > 0,
            "Invalid result family or state")
    require(type(avg_opt) is int and avg_opt in (0, 1), "Unknown SCL averaging option")
    name = result_name(quantity)
    call = f'SCLFringeDCToModel({family.upper()},{avg_opt},n,v,{state},"{name}");'
    require(scl.count("SCLFringeDCToModel(") == 1 and call in scl.splitlines(),
            "Wrong result caption, state or entity type")
    image = read_fringe(png, quantity)
    with Image.open(png, formats=("PNG",)) as raw:
        title = decode_title(np.asarray(raw)[:, :, :3], file_version)
    labels = match_title(header, title)
    labels.update(quantity=quantity, result_name=name,
                  result_label_kind="derived" if quantity == "mean_stress" else "native")
    return labels, image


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
