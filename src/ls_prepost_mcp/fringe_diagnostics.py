"""Bounded Q02 failure details. A disagreement never authorizes publication."""

import math

REL_TOL = 1e-6
MAX_EXAMPLES = 8


class FieldMismatch(ValueError):
    """Keep the original human-readable error and the measurements behind it."""

    def __init__(self, message: str, **details):
        super().__init__(message)
        self.details = details


def check_values(reader, native):
    """Check the full living population by user ID with no absolute tolerance."""
    if not reader or reader.keys() != native.keys():
        raise ValueError("Expected identical nonempty live user ID sets")
    count, max_error, examples = 0, 0.0, []
    worst = None
    for uid, value in native.items():
        expected = reader[uid]
        if not (math.isfinite(expected) and math.isfinite(value)):
            raise ValueError("Expected finite field values")
        if math.isclose(value, expected, rel_tol=REL_TOL):
            max_error = max(max_error, abs(value - expected))
            continue
        count += 1
        # Scale before subtracting so opposing near-limit values stay JSON-safe.
        scale = max(abs(value), abs(expected))
        relative = abs(value / scale - expected / scale)
        if len(examples) < MAX_EXAMPLES or worst is None or relative > worst["relative_error"]:
            sample = dict(id=uid, reader=expected, native=value, relative_error=relative)
            if len(examples) < MAX_EXAMPLES:
                examples.append(sample)
            if worst is None or relative > worst["relative_error"]:
                worst = sample
    if count:
        raise FieldMismatch(
            f"Native field differs at element {examples[0]['id']}", kind="field_values",
            compared=len(native), mismatches=count, relative_tolerance=REL_TOL, absolute_tolerance=0.0,
            examples=examples, worst=worst,
        )
    return max_error


def check_legend(image, *, time, quantity, reader, native):
    """Compare the unmodified image with each source, including rounded labels and user IDs."""
    from .fringe_image import compare

    sources = {"reader": reader, "native": native}
    errors = {name: compare(image, time=time, values=values, quantity=quantity)
              for name, values in sources.items()}
    if not any(errors.values()):
        return
    first = next(name for name in sources if errors[name])
    extrema = {}
    for key, reduce in (("min", min), ("max", max)):
        uid = image[key + "_id"]
        extrema[key] = dict(
            displayed_label=image[key], displayed_id=uid,
            reader=reduce(reader.values()), native=reduce(native.values()),
            reader_at_displayed_id=reader.get(uid), native_at_displayed_id=native.get(uid),
        )
    raise FieldMismatch(
        f"Image disagrees with {first}: {errors[first]}", kind="image", errors=errors,
        extrema=extrema, displayed_ticks=image["ticks"], displayed_time=image["time"], expected_time=time,
    )
