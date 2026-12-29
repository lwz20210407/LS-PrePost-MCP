"""Exercise empty selection arrays separately from empty element tables."""
import pytest

from tests.test_scoped_mesh import native_model, snapshot


class NativeSelection(dict):
    def __init__(self, count):
        super().__init__(native_model(), selected=range(count))
        self.reads = 0

    def __getitem__(self, key):
        if key == "selected":
            self.reads += 1
            if self.reads > 1:
                raise SystemError("NULL selection_ids")
        return super().__getitem__(key)


def test_zero_selection_avoids_the_native_array_read():
    model = NativeSelection(0)
    assert snapshot(model)["selection_ids"] == []
    assert model.reads == 1


def test_populated_selection_native_error_cannot_become_empty():
    with pytest.raises(SystemError, match="NULL selection_ids"):
        snapshot(NativeSelection(1))


def test_large_selection_remains_unknown():
    model = NativeSelection(2_000_000)
    assert snapshot(model)["selection_ids"] is None
    assert model.reads == 1
