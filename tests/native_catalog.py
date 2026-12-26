"""Select the I04 acceptance set from the raw tools/run_* script inventory."""

import pytest

from tools.native_regression import cases


def acceptance_cases():
    # I09's agent evaluator has its own CLI and output contract, not a native workspace.
    return [case for case in cases() if case.script.name != "run_l3.py"]


def acceptance_inputs(inputs):
    unknown = set(inputs) - {case.id for case in acceptance_cases()}
    if unknown:
        raise pytest.UsageError("Not an I04 acceptance case: " + ", ".join(sorted(unknown)))
    return inputs
