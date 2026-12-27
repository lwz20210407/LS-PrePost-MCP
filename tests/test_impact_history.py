"""Check the public projectile example without needing an LS-PrePost installation."""

import copy
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from examples.workflows import impact_history as impact

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "docs/decisions/evidence/q05-impact-history"
IMAGES = ROOT / "docs/images"
OBS = json.loads((RUN / "observations.json").read_bytes())
HISTORY = (RUN / "impact-history.csv").read_bytes()


def series():
    rows = list(csv.DictReader(HISTORY.decode().splitlines()))
    return tuple(np.array([float(row[key]) for row in rows]) for key in ("time", "value"))


def test_public_impact_receipts_and_curve_match_the_published_example():
    assert OBS["source"] == impact.SOURCE and OBS["family_sha256"] == impact.FAMILY
    assert OBS["script_sha256_lf"] == hashlib.sha256(
        Path(impact.__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert set(OBS["jobs"]) == {"full", "compact"}
    assert len({item[k] for item in OBS["jobs"].values() for k in ("history", "fringe")}) == 4
    assert set(OBS["files"]) == {"impact-fringe.png", "impact-history.svg", "impact-history.csv"}
    for name, digest in OBS["files"].items():
        data = (RUN if name.endswith(".csv") else IMAGES).joinpath(name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest
    times, expected = series()
    values, peaks = impact.check_history(HISTORY, times, expected)
    assert values.size == 16 and np.all(np.diff(times) > 0)
    assert peaks == OBS["peak_states"] == [15, 16] and times[-2:].tolist() == OBS["peak_times"]
    assert values.max() == OBS["maximum"] == OBS["native"]["maximum"]["value"]
    assert OBS["native"]["legend"]["max_id"] == OBS["element_id"] == 1722
    assert OBS["native"]["legend"]["min_id"] == 305
    assert OBS["native"]["version"] == "4.14.0.1" and OBS["native"]["mode"] == "private_desktop"
    assert impact.chart(times, values) == (IMAGES / "impact-history.svg").read_bytes()
    with Image.open(IMAGES / "impact-fringe.png") as picture:
        assert picture.format == "PNG" and picture.size == (1657, 767)
        picture.verify()


@pytest.mark.parametrize("change", ["swapped_time", "deleted", "altered", "lost_peak", "wrong_rows"])
def test_wrong_history_fails_closed(change):
    times, expected = series()
    lines = HISTORY.decode().splitlines()
    if change == "swapped_time":
        lines[-2], lines[-1] = lines[-1], lines[-2]
    elif change == "deleted":
        lines[4] = lines[4][:-1] + "0"
    elif change == "altered":
        lines[3] = f"{times[2]},0.5,1"
    elif change == "lost_peak":
        expected[-1] *= 0.9
        lines[-1] = f"{times[-1]},{expected[-1]},1"
    else:
        lines.pop()
    with pytest.raises(ValueError):
        impact.check_history("\n".join(lines).encode(), times, expected)


def test_fringe_matches_history_and_rejects_wrong_id_or_scope():
    times, values = series()
    native = OBS["native"]
    data = dict(family_sha256=OBS["family_sha256"], family="solid", quantity="von_mises",
                state=OBS["state"], time=OBS["time"], requested_time=70.02, units="as_stored",
                time_units="as_stored", view="isometric", zoom=0.55, averaging="none",
                total_in_scope=5664, alive=5050, deleted=614, image=native["legend"],
                titles=dict(observed="Projectile Penetrating Plate"),
                extrema=dict(max=native["maximum"], count=5050))
    impact.check_fringe(data, times, values)
    for key, value in (("state", 15), ("alive", 5664), ("family", "shell"), ("requested_time", 70.01)):
        with pytest.raises(ValueError):
            impact.check_fringe(dict(data, **{key: value}), times, values)
    for key, value in (("max_id", 1721), ("max", "0.01780")):
        wrong = copy.deepcopy(data)
        wrong["image"][key] = value
        with pytest.raises(ValueError):
            impact.check_fringe(wrong, times, values)
