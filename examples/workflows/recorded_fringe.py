"""Inspect an A07 run_recipe job for Ansys' public projectile example, without native execution."""

import argparse
import hashlib
import json
import re
from pathlib import Path

VERSION = "4.13.0.1"
FAMILY = "2892505469e226bce7befdbaec2de459d118d4650ae12d28a57c7bb56726a4da"
COUNTS = {"nodes": 7668, "elements": 5664, "states": 16}
TEMPLATE = (
    "background 1 1 1\r\nstate {{state}}\r\nisometric x\r\nrotang -19\r\nrz\r\nac\r\n"
    "zoom 0.86\r\nfringe {{fringe}}\r\nrange avgfrng none\r\nshowlegend 1\r\ntimestamp 1\r\n"
    'print png "view.png" opaque enlisted "OGL1x1"\r\n'
)
# These are the two built-in X/Y captions in the 4.13 export, distinct from the SCL captions.
CAPTIONS = {
    "stress_x": "3009ab9e12137508f2631652271a04b75cafd16840ac49d35b4185d92566d172",
    "stress_y": "05921946f50454d8aaede5d219dbf531b404489006ba9937124b5f725b8b4587",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def family_digest(folder):
    paths = sorted(folder.glob("d3plot*"))
    require(len(paths) == 17 and all(p.is_file() and p.resolve() == p for p in paths),
            "Expected the 17 original d3plot files")
    return digest("".join(f"{p.name}\t{digest(p.read_bytes())}\n" for p in paths).encode())


def read_builtin(png, quantity):
    """Decode the case-sensitive caption, colored model, solid extrema and unobstructed scale."""
    import numpy as np
    from PIL import Image

    from ls_prepost_mcp.fringe_image import _HEAD, _RGB, _SCALE, _read, _region_pixels, decode_title

    with Image.open(png, formats=("PNG",)) as image:
        require(image.size == (3300, 2550) and image.mode in ("RGB", "RGBA") and not image.is_animated,
                "Unsupported PNG profile")
        pixels = np.asarray(image)
    require(pixels.shape[2] == 3 or np.all(pixels[:, :, 3] == 255), "Unexpected transparency")
    rgb = pixels[:, :, :3]
    require(np.all(rgb[169:889, 3185:3212] == np.repeat(_RGB, 72, axis=0)[:, None, :]), "Wrong color bands")
    ink = (rgb[:910] == 0).all(axis=2)
    mask = digest(np.packbits(ink[84:106, 30:730]).tobytes())
    require(quantity in CAPTIONS and mask == CAPTIONS[quantity], "Wrong built-in 4.13 field title")
    result = dict(quantity=quantity, time_digits=6, ticks=[], region_pixels=_region_pixels(rgb[510:2040, 660:2640]))
    for y, key in ((51, "time"), (117, "min"), (150, "max")):
        text = _read(ink[y:y + 29, 30:730], _HEAD)
        expr = "Time=" if key == "time" else key + "="
        suffix = "" if key == "time" else r",atelem#([1-9]\d*)"
        hit = re.fullmatch(expr + r"(-?\d+(?:\.\d+)?(?:e[+-]\d+)?)" + suffix, text)
        require(hit, f"Invalid {key} label")
        result[key] = hit[1]
        if key != "time":
            result[key + "_id"] = int(hit[2])
    for step in range(11):
        y = 169 + step * 72
        roi = rgb[y - 37:y + 4, 2873:3145]
        require(np.all(roi.max(axis=2) == roi.min(axis=2)), f"Geometry overlaps legend label {step}")
        text = _read(ink[y - 37:y + 4, 2873:3145], _SCALE)
        require(re.fullmatch(r"-?\d\.\d{3}e[+-]\d{2}", text), f"Invalid legend label {step}")
        result["ticks"].append(text)
    return result, decode_title(rgb, VERSION)


def verify(job: Path, review_sha256: str, state: int, fringe: int):
    """Re-read the artifacts, original family and recipe beside this job in the same workspace."""
    require(type(state) is int and type(fringe) is int and (state, fringe) in {(8, 1), (16, 2)},
            "The two reviewed combinations are (8, 1) and (16, 2)")
    job = job.resolve(strict=True)
    receipt = json.loads((job / "recipe-result.json").read_bytes())
    manifest = json.loads((job / "job.json").read_bytes())
    require(receipt["job_id"] == manifest["job_id"] == job.name and receipt["operation"] == "run_recipe"
            and receipt["backend"] == "lsprepost" and receipt["status"] == manifest["status"] == "succeeded",
            "Expected a completed native recipe job")
    process = manifest["process"]
    require(process["capabilities"]["file_version"] == VERSION and process["launch_mode"] == "c"
            and not process["graphics"] and not process["timed_out"] and process["returncode"] == 0,
            "Unexpected native execution profile")
    data = receipt["data"]
    require(data["counts"] == COUNTS and data["declared_contract_verified"]
            and not data["native_echo"]["decoding_lossy"] and not data["native_echo"]["errors"],
            "Invalid native contract")
    recipe = data["recipe"]
    source = re.fullmatch(r"recorded_([0-9a-f]{32})", recipe["id"])
    require(source, "Unexpected recipe ID")
    original = job.parent / source[1]
    require(original.resolve() == original, "Redirected recipe directory")
    template = (original / "template.cfile").read_bytes()
    definition = (original / "recipe.yaml").read_bytes()
    require(template == TEMPLATE.encode() and digest(template) == recipe["template_sha256"]
            and digest(definition) == recipe["source"]["sha256"]
            and digest(definition + b"\0" + template) == review_sha256 == recipe["review_sha256"],
            "Recipe or review digest changed")
    params = {"state": state, "fringe": fringe}
    program = TEMPLATE.replace("{{state}}", str(state)).replace("{{fringe}}", str(fringe))
    require(recipe["parameters"] == params and data["rendered_source"] == program
            and (job / "program.cfile").read_bytes() == program.encode(), "Parameter or command mismatch")
    echo = (job / "native-echo.log").read_text(encoding="utf8").splitlines()
    lines = program.splitlines()
    require(sum(echo[i:i + len(lines)] == lines for i in range(len(echo))) == 1, "Missing or repeated command block")
    png = job / "view.png"
    image_hash = digest(png.read_bytes())
    require(any(Path(a["path"]).name == png.name and a["kind"] == "png" and a["sha256"] == image_hash
                and a["verification"] == "verified" for a in receipt["artifacts"]), "Unverified image")
    require(family_digest(job) == FAMILY, "Unexpected projectile model")
    return compare_field(job, png, state, fringe, image_hash)


def compare_field(job, png, state, fringe, image_hash):
    import numpy as np
    from lasso.dyna import ArrayType as A
    from lasso.dyna import D3plot

    from ls_prepost_mcp.fringe_image import compare, match_title

    d3 = D3plot(str(job / "d3plot"))
    arrays = d3.arrays
    stress = arrays[A.element_solid_stress]
    ids = arrays[A.element_solid_ids]
    original = arrays[A.element_solid_is_alive][0]
    alive = arrays[A.element_solid_is_alive][state - 1]
    require(stress.shape == (16, 5664, 1, 6) and len(arrays[A.node_ids]) == 7668
            and len(set(ids)) == len(ids) == 5664, "Unexpected result layout")
    require(np.array_equal(original, arrays[A.element_solid_part_indexes] + 1)
            and np.logical_or(alive == 0, alive == original).all(), "Unexpected deletion flags")
    values = {int(i): float(v) for i, v, a in zip(ids, stress[state - 1, :, 0, fringe - 1], alive, strict=True) if a}
    time = float(arrays[A.global_timesteps][state - 1])
    quantity = ("stress_x", "stress_y")[fringe - 1]
    observed, title = read_builtin(png, quantity)
    labels = match_title(d3.header, title)
    errors = compare(observed, time=time, values=values, quantity=quantity)
    require(not errors, f"Image disagrees with d3plot: {errors}")
    require(digest(png.read_bytes()) == image_hash and family_digest(job) == FAMILY, "Artifacts changed")
    expected = dict(time=time, quantity=quantity, alive=len(values), low=min(values.values()),
                    high=max(values.values()), low_id=min(values, key=values.get), high_id=max(values, key=values.get))
    return dict(image=observed, labels=labels, expected=expected, errors=errors, image_sha256=image_hash)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("--review-sha256", required=True)
    parser.add_argument("--state", type=int, required=True)
    parser.add_argument("--fringe", type=int, required=True)
    print(json.dumps(verify(**vars(parser.parse_args())), indent=2, allow_nan=False))
