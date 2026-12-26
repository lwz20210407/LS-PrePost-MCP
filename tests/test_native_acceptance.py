"""I04 legacy native entrypoints. The I09 scenario evaluator has its own CLI."""

import json

import pytest

from tests.native_catalog import acceptance_cases, acceptance_inputs
from tools.native_regression import run_case


@pytest.fixture(scope="session")
def native_inputs(native_inputs):
    """Restrict the plugin's validated input map only for this acceptance module."""
    return acceptance_inputs(native_inputs)


@pytest.mark.native
@pytest.mark.parametrize("acceptance_case", [
    pytest.param(case, id=case.id, marks=[pytest.mark.gui] if case.gui else []) for case in acceptance_cases()
], indirect=True)
def test_legacy_acceptance(acceptance_case, pytestconfig, request):
    case, argv, directory = acceptance_case
    result = run_case(case, argv, directory, pytestconfig.getoption("--native-timeout"))
    (directory / "verified.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    request.node.user_properties.append(("native_evidence", str(directory / "verified.json")))
