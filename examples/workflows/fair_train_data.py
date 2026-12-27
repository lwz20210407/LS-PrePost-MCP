"""Read the fixed FAIR Train v1 raw tensile workbooks, without unpacking or running archive code."""

import hashlib
import io
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

from examples.workflows.engineering_request import require

DOI = "https://doi.org/10.5281/zenodo.19007867"
SHA256 = "e2f0aa23c3d9ec3982b18157791b5479dfa37e66b5decc501776b418a52fe0ed"
SPECIMENS = (269, 272, 273, 274, 275, 276, 277, 278, 279, 280, 281)
_HEADERS = {"A": "Index", "B": "Load (N)", "C": "Crosshead (mm)", "D": "Extensometer (mm)", "E": "Time (sec)"}


@dataclass(frozen=True)
class Specimen:
    test_number: int
    workbook: str
    sha256: str
    area: float
    gauge: float
    stated_peak_n: float
    stated_uts_mpa: float
    rows: int
    # Original sample order and offsets, from index 0 through the first maximum force.
    loading: tuple[tuple[float, float, float, float], ...]


def _sheet(book, number, strings):
    xml = ET.fromstring(book.read(f"xl/worksheets/sheet{number}.xml"))
    for row in xml.findall(".//{*}row"):
        values = {}
        for cell in row.findall("{*}c"):
            raw = cell.findtext("{*}v")
            if raw is None:
                continue
            column = cell.attrib["r"].rstrip("0123456789")
            require(column not in values, "Duplicate worksheet cell")
            values[column] = strings[int(raw)] if cell.get("t") == "s" else float(raw)
        if values:
            yield values


def _validate(labels, summary, header, history):
    require(header == _HEADERS, "Expected time in seconds, load in N and measured motions in mm")
    expected = {"B": "Width (mm)", "D": "Thickness (mm)", "F": "Initial Marked Gage Length (mm)",
                "G": "Area (mm²)", "I": "Maximum Force (N)", "O": "Ultimate Tensile Strength (N/mm²)"}
    require(all(labels.get(key) == name for key, name in expected.items()), "Unexpected specimen columns")
    require(all(math.isfinite(summary[key]) and summary[key] > 0 for key in expected), "Invalid specimen dimensions")
    area, gauge = summary["G"], summary["F"]
    require(math.isclose(area, summary["B"] * summary["D"], rel_tol=1e-13), "Original area mismatch")
    rows = []
    for index, row in enumerate(history):
        require(row.keys() == header.keys() and row["A"] == index, "Missing, unordered or duplicated sample")
        time, force, slide, extension = (row[key] for key in "EBCD")
        require(all(math.isfinite(x) for x in (time, force, slide, extension)), "Non-finite raw observation")
        require(not rows or time > rows[-1][0], "Non-increasing measurement clock")
        rows.append((time, force, slide, extension))
    require(len(rows) >= 2, "Too few samples")
    peak = max(range(len(rows)), key=lambda i: rows[i][1])
    force = rows[peak][1]
    # The two displayed summary quantities have three digits after the decimal point.
    require(peak > 0 and abs(force - summary["I"]) <= 0.0005
            and abs(force / area - summary["O"]) <= 0.0005, "Force or strength disagrees with published summary")
    selected = tuple(rows[:peak + 1])
    require(all(1 + r[3] / gauge > 0 for r in selected), "Invalid extensometer strain")
    return area, gauge, summary["I"], summary["O"], len(rows), selected


def read_archive(path: Path, numbers):
    """Accept only the cited archive. Workbooks and worksheet text are never written to disk."""
    numbers = tuple(numbers)
    require(numbers and all(type(n) is int and n in SPECIMENS for n in numbers)
            and len(set(numbers)) == len(numbers), "Expected distinct FAIR Train test numbers")
    with path.open("rb") as file:
        archive = file.read(13_200_818)
    require(hashlib.sha256(archive).hexdigest() == SHA256, "Expected the original FAIR Train v1 archive")
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        files = {}
        for name in source.namelist():
            match = re.fullmatch(r"TensileTestProject/data/dataClass2025/rawData/[^/]*"
                                 r"\(Extensometer-Crosshead\) (\d+)-[^/]*\.xlsx", name)
            if match:
                number = int(match[1])
                require(number not in files, "Duplicate workbook")
                files[number] = name
        require(set(files) == set(SPECIMENS), "Missing or unexpected workbooks")
        for number in numbers:
            name = files[number]
            data = source.read(name)
            with zipfile.ZipFile(io.BytesIO(data)) as book:
                strings = [entry.findtext("{*}t") for entry in ET.fromstring(book.read("xl/sharedStrings.xml"))]
                labels, summary = _sheet(book, 1, strings)
                samples = _sheet(book, 2, strings)
                values = _validate(labels, summary, next(samples), samples)
            yield Specimen(number, name, hashlib.sha256(data).hexdigest(), *values)
