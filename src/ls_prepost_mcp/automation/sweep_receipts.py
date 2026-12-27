"""A09. Strict local receipt and path checks shared by measurement and model-edit sweeps."""

import hashlib
import json

from ..domain.model.access import root_guard


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _hash(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _owned(root, path):
    root_guard((root,))(path)
    _require(path.is_relative_to(root) and path.resolve() == path, "Unexpected sweep path or link")
    return path


def _read(root, path):
    def unique(pairs):
        obj = dict(pairs)
        _require(len(obj) == len(pairs), "Duplicate sweep receipt key")
        return obj

    def invalid_number(token):
        raise ValueError(f"Non-finite sweep receipt number: {token}")

    _owned(root, path)
    _require(path.is_file() and path.stat().st_size <= 8 * 1024**2, "Missing or excessive receipt")
    return json.loads(path.read_bytes(), object_pairs_hook=unique, parse_constant=invalid_number)
