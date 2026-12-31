"""G04. A verified beam is not omitted; an unsupported mass declaration must be reported."""
from types import SimpleNamespace

import pytest

from examples.workflows.paired_identify import _keyword_coverage
from ls_prepost_mcp.entity_query import BEAM_SCOPE

BEAM = "*ELEMENT_BEAM"
MASS = "*ELEMENT_MASS_PART"
WARN = "Ownership/bounds omit unsupported element connectivity"


def response(beam=False, omitted=()):
    data = {"beam_scope": BEAM_SCOPE} if beam else {}
    if omitted:
        data["omitted_element_keywords"] = list(omitted)
    return SimpleNamespace(data=data, warnings=[WARN] if omitted else [], status="partial" if omitted else "succeeded")


@pytest.mark.parametrize("beams", [True, False])
@pytest.mark.parametrize("masses", [True, False])
def test_only_non_geometric_mass_is_reported_as_omitted(beams, masses):
    extras = ([BEAM] if beams else []) + ([MASS] if masses else [])
    job = response(beams, [MASS] if masses else [])
    _keyword_coverage(extras, job)
    for key, value in (("status", "partial" if not masses else "succeeded"), ("warnings", [] if masses else [WARN])):
        broken = SimpleNamespace(**vars(job))
        setattr(broken, key, value)
        with pytest.raises(ValueError, match="connectivity gap"):
            _keyword_coverage(extras, broken)


@pytest.mark.parametrize(("extras", "reply"), [
    ([BEAM], response()), ([BEAM], response(True, [BEAM])),
    ([BEAM, MASS], response(True)), ([BEAM, MASS], response(True, [BEAM, MASS])),
    ([], response(True)), ([], response(False, [MASS])),
    (["*ELEMENT_TSHELL"], response()), ([BEAM, "*ELEMENT_DISCRETE"], response(True)),
])
def test_missing_unexpected_and_unchecked_endpoints_are_rejected(extras, reply):
    with pytest.raises(ValueError):
        _keyword_coverage(extras, reply)


def test_incomplete_beam_scope_is_not_proof_of_both_endpoints():
    job = response(True)
    job.data["beam_scope"] = "orientation only"
    with pytest.raises(ValueError, match="beam endpoint"):
        _keyword_coverage([BEAM], job)
