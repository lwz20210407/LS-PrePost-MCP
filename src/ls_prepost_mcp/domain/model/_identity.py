"""Lossless identity-input normalization, not keyword text decoding or range policy."""

from collections.abc import Mapping

import numpy as np

from .fields import FieldError


def exact_integer(value: object, name: str) -> int:
    """Return a Python int without truncating a numeric scalar or accepting a flag.

    Integer strings and exact integer-valued scalars retain the existing model
    input forms. A field's caller separately decides positivity, zero and range.
    This function performs no filesystem access and does not parse keyword cards.
    """
    if isinstance(value, (bool, np.bool_, np.ndarray)):
        raise FieldError(f"{name} must be an integer identity, not a Boolean or array")
    try:
        result = int(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise FieldError(f"{name} must be an integer identity") from error
    if not isinstance(value, str) and value != result:
        raise FieldError(f"{name} must be an integer identity; fractional values cannot select an entity")
    return result


def identity_sequence(value: object, label: str) -> list[int]:
    """Do not interpret scalar text, bytes or mapping keys as several user IDs."""
    if isinstance(value, (str, bytes, bytearray, memoryview, Mapping)):
        raise FieldError(f"{label} needs a sequence of integer identities, not text, bytes or a mapping")
    try:
        return [exact_integer(item, label) for item in value]
    except TypeError as error:
        raise FieldError(f"{label} needs a sequence of integer identities") from error


def part_filter(value: object, label: str) -> dict:
    """Copy a geometric selection and normalize its optional Part IDs."""
    if not isinstance(value, Mapping):
        raise FieldError(f"{label} must be a selection mapping")
    result = dict(value)
    if "parts" in result:
        result["parts"] = identity_sequence(result["parts"], f"{label} Part ID")
    return result
