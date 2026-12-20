"""Indices and severity classes (spec §5.4, ADR 0011)."""

import numpy as np
import pytest

from terrascan.pipeline.indices import IGNORE, dnbr, nbr, ndvi, severity_class


def f32(*values: float) -> np.ndarray:
    return np.array(values, dtype=np.float32)


def test_indices_match_hand_computed_values() -> None:
    assert ndvi(f32(0.4), f32(0.1))[0] == pytest.approx(0.6, abs=1e-4)
    assert nbr(f32(0.1), f32(0.3))[0] == pytest.approx(-0.5, abs=1e-4)


def test_index_of_two_zeros_is_zero() -> None:
    assert nbr(f32(0.0), f32(0.0))[0] == 0.0


def test_dnbr_is_positive_for_vegetation_loss() -> None:
    assert dnbr(f32(0.6), f32(-0.1))[0] == pytest.approx(0.7, abs=1e-6)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(-0.5, 1), (0.0999, 1), (0.10, 2), (0.2699, 2), (0.27, 3), (0.6599, 3), (0.66, 4), (1.5, 4)],
)
def test_class_includes_lower_edge(value: float, expected: int) -> None:
    assert severity_class(f32(value))[0] == expected


def test_nan_is_ignored() -> None:
    classes = severity_class(f32(np.nan, 0.7))
    assert classes.tolist() == [IGNORE, 4]
    assert classes.dtype == np.uint8
