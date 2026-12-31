"""Q02 nodal legends and exact extremum identities without modifying the field."""

import math
from decimal import Decimal
from fractions import Fraction

import numpy as np

from .fringe_image import compare


def _ticks(low):
    # Ten ascending additions, mirroring the residual observed on the native
    # zero endpoint. Check representability at every step, including the last.
    increment = -low / 10
    target = Fraction.from_float(low)
    exact = Fraction.from_float(increment) == -target / 10
    value = low
    for n in range(1, 11):
        value += increment
        exact &= Fraction.from_float(value) == target * (10 - n) / 10
    return exact, value


def _labels(low):
    # Keep every expected four-significant-digit label on the original scale.
    start = Decimal(str(low))
    decimal = tuple(format(start * i / 10, ".3e") for i in range(1, 11))
    binary = tuple(format(low * i / 10, ".3e") for i in range(1, 11))
    # At halfway values, decimal arithmetic, binary64 interpolation and
    # successive additions can round the last printed digit differently.
    ascending = []
    value = low
    for _ in range(10):
        ascending.append(format(value, ".3e"))
        value -= low / 10
    return decimal, binary, tuple(ascending)


def legend_range(quantity, low, high):
    """Return a display range only. Raw extrema, signed values and nodal IDs stay intact."""
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (low, high)) or not low < high:
        raise ValueError("Expected finite, strictly ordered nodal extrema")
    plan = dict(
        data_min=low,
        data_max=high,
        display_min=low,
        display_max=high,
        divisions=10,
        policy="raw_extrema",
        outward_steps=0,
    )
    # Only the observed negative-to-zero displacement components are eligible.
    if quantity not in ("disp_y", "disp_z") or high != 0 or not low < 0:
        return plan
    bound = float(low)
    limits = np.finfo(np.float32)
    if not float(limits.tiny) * 10 <= -bound <= float(limits.max):
        return plan
    start = np.float32(bound)
    # A displacement derived by subtracting the initial coordinate can have
    # more bits than the renderer stores. Never replace the raw displacement.
    # Move only when the projected grid has a nonzero residual and all ten
    # nonzero labels agree with the nominal grid before and after expansion.
    projected = float(start)
    labels = _labels(bound)
    if _ticks(projected)[1] == 0 or _labels(projected) != labels:
        return plan
    value = start
    for count in range(1, 6):
        with np.errstate(over="ignore"):
            value = np.nextafter(value, np.float32(-np.inf))
        edge = float(value)
        if not math.isfinite(edge) or edge >= bound:
            break
        exact, final = _ticks(edge)
        if exact and final == 0:
            if _labels(edge) == labels:
                plan.update(display_min=edge, policy="outward_float32_exact_tenths", outward_steps=count)
                if projected != bound:
                    plan["float32_origin"] = projected
            break
    return plan


def _extremum(values, which):
    extreme = (min if which == "min" else max)(values.values())
    return float(extreme), sorted(k for k, v in values.items() if v == extreme)


def _projection(values):
    ids = list(values)
    reference = np.asarray([values[k] for k in ids], dtype=np.float64)
    with np.errstate(over="ignore", under="ignore"):
        stored = reference.astype(np.float32)
    if not np.isfinite(stored).all() or np.any((reference != 0) & (stored == 0)):
        return None
    return dict(zip(ids, stored.tolist(), strict=True))


def extrema_ids(image, reader, native):
    """Report exact ties. A shared float32 projection is solely a mismatch diagnostic."""
    if (
        not reader
        or reader.keys() != native.keys()
        or any(type(k) is not int or k <= 0 for k in reader)
        or not all(math.isfinite(v) for source in (reader, native) for v in source.values())
    ):
        raise ValueError("Unaligned or invalid nodal extremum inputs")
    details = {}
    for which in ("min", "max"):
        displayed = image[which + "_id"]
        if type(displayed) is not int or displayed not in reader:
            raise ValueError("Image refers to a node outside the verified population")
        rv, ri = _extremum(reader, which)
        nv, ni = _extremum(native, which)
        exact = displayed in ri and displayed in ni
        item = dict(
            displayed_id=displayed,
            reader_value=rv,
            native_value=nv,
            reader_ids=ri,
            native_ids=ni,
            displayed_id_exact_in_both=exact,
        )
        details[which] = item
        if exact:
            continue
        item.update(
            reader_at_displayed_id=float(reader[displayed]), native_at_displayed_id=float(native[displayed])
        )
        left, right = _projection(reader), _projection(native)
        if left is None or right is None:
            continue
        a, ids_a = _extremum(left, which)
        b, ids_b = _extremum(right, which)
        both = sorted(set(ids_a) & set(ids_b))
        if a == b and len(both) > 1 and displayed in both:
            item["float32_projection"] = dict(value=a, ids_in_both=both, diagnostic_only=True)
    return details


class NodalImageMismatch(ValueError):
    """Report identities separately from the reason that verification failed."""

    def __init__(self, origin, errors, details):
        self.extremum_diagnostics = details
        note = ""
        for which in ("min", "max"):
            if which + "_id" in errors:
                item = details[which]
                note += f" {which} displayed ID {item['displayed_id']}, exact reader IDs {item['reader_ids']}"
                note += f", exact native IDs {item['native_ids']}."
                if "float32_projection" in item:
                    projected = item["float32_projection"]["ids_in_both"]
                    note += f" Shared float32 projection (diagnostic only) {projected}. Verification denied."
        super().__init__(f"Nodal image disagrees with {origin}: {errors}" + note)


def check_image(image, time, reader, native, quantity):
    """Require both original comparisons and the requested display ticks. Never rewrite a label."""
    details = extrema_ids(image, reader, native)
    for origin, values in (("reader", reader), ("native", native)):
        errors = compare(image, time=time, values=values, quantity=quantity)
        if errors:
            raise NodalImageMismatch(origin, errors, details)
    plan = legend_range(quantity, details["min"]["reader_value"], details["max"]["reader_value"])
    if plan["outward_steps"]:
        if (
            details["min"]["native_value"] < plan["display_min"]
            or details["max"]["native_value"] > plan["display_max"]
        ):
            raise NodalImageMismatch("requested legend bounds", ["native extrema outside range"], details)
        low = Decimal(str(plan["display_min"]))
        for i, label in enumerate(image["ticks"]):
            expected = low * i / 10
            tolerance = Decimal(1).scaleb(expected.adjusted() - 3) / 2 if expected else Decimal(0)
            if abs(Decimal(label) - expected) > tolerance:
                raise NodalImageMismatch("requested legend bounds", [f"tick[{i}]"], details)
    return details
