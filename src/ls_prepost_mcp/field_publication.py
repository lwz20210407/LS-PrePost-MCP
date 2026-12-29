"""Read back the complete field before publishing any format at its documented path."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .core.contracts import Artifact
from .domain.results import export


def _check(path, raw, units):
    decoded = export.read_field(path)
    expected = raw["values"]
    if path.suffix == ".csv" and not raw.get("components"):
        # The scalar CSV format records nine significant digits. Check those exact
        # decimal values, with no tolerance for a change in the last stored digit.
        expected = np.fromiter((float(format(v, ".9g")) for v in expected), dtype=float, count=len(expected))
    metadata = json.loads(json.dumps(export._meta(raw, units), default=str))
    if not (
        np.array_equal(decoded["ids"], raw["ids"])
        and np.array_equal(decoded["values"], expected, equal_nan=True)
        and np.array_equal(decoded["alive"], raw["alive"])
        and decoded["meta"] == metadata
    ):
        raise ValueError("Field export round trip changed entity IDs, values, validity or metadata")
    return metadata


def _discard_created(path, identity):
    """A failed second publication must never remove an older or replacement file."""
    try:
        if os.path.samestat(path.lstat(), identity):
            path.unlink()
    except FileNotFoundError:
        pass


class FieldPublication:
    """The caller owns cleanup through its ExitStack until the final reader and native checks pass."""

    def __init__(self, stack, directory, stem, raw, units, requested, *, batched=False):
        self.artifacts = []
        if requested == "none":
            return
        formats = ("csv", "npz") if requested in ("both", "all") else (requested,)
        self.scratch = Path(stack.enter_context(TemporaryDirectory(dir=directory)))
        self.grouped = batched
        self.destination = directory / "tensor" if batched else directory
        for fmt in formats:
            path = self.scratch / f"{stem}.{fmt}"
            saved = export.export_field(raw, path, units=units, fmt=fmt)
            metadata = _check(path, raw, units)
            self.artifacts.append(Artifact(
                path=str(self.destination / path.name), kind=fmt, sha256=saved["sha256"],
                size_bytes=path.stat().st_size, verification="verified", metadata=metadata,
            ))

    def publish(self):
        if not self.artifacts:
            return
        if {p.name for p in self.scratch.iterdir()} != {Path(a.path).name for a in self.artifacts}:
            raise ValueError("Unexpected field output before publication")
        for item in self.artifacts:
            candidate = self.scratch / Path(item.path).name
            if candidate.resolve(strict=True) != candidate or not candidate.is_file():
                raise ValueError("Invalid field output path")
            with candidate.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != item.sha256:
                    raise ValueError("Field export changed before publication")
        if self.grouped:
            if self.destination.exists() or self.destination.is_symlink():
                raise FileExistsError("Tensor publication directory already exists")
            self.scratch.rename(self.destination)
        else:
            # Single-batch consumers use files directly under the job directory.
            # Exclusive creation and ownership-aware rollback preserve that layout.
            with ExitStack() as rollback:
                for item in self.artifacts:
                    target = Path(item.path)
                    with (self.scratch / target.name).open("rb") as src, target.open("xb") as dst:
                        rollback.callback(_discard_created, target, os.fstat(dst.fileno()))
                        shutil.copyfileobj(src, dst)
                for item in self.artifacts:
                    with Path(item.path).open("rb") as published:
                        if hashlib.file_digest(published, "sha256").hexdigest() != item.sha256:
                            raise ValueError("Published field differs from verified export")
                rollback.pop_all()
