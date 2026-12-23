"""Metrics on hand-computed cases (T-3.2)."""

import math

import numpy as np
import pytest

from terrascan.ml.metrics import Confusion


def confusion(label: list[int], prediction: list[int], n: int = 2) -> Confusion:
    result = Confusion(n)
    result.add(np.array(label), np.array(prediction))
    return result


def test_hand_computed_two_classes() -> None:
    # label:      1 1 1 2 2 0
    # prediction: 1 2 1 2 1 2   (the last pixel is Ignore and does not count)
    c = confusion([1, 1, 1, 2, 2, 0], [1, 2, 1, 2, 1, 2])
    assert c.matrix.tolist() == [[0, 0, 0], [0, 2, 1], [0, 1, 1]]
    # class 1: TP 2, FP 1, FN 1 -> IoU 2/4, F1 4/6. class 2: TP 1, FP 1, FN 1 -> 1/3, 2/4.
    assert c.iou(1) == pytest.approx(0.5)
    assert c.iou(2) == pytest.approx(1 / 3)
    assert c.f1(1) == pytest.approx(2 / 3)
    assert c.f1(2) == pytest.approx(0.5)
    assert c.mean_iou() == pytest.approx((0.5 + 1 / 3) / 2)
    assert c.accuracy() == pytest.approx(3 / 5)


def test_missing_prediction_is_a_miss_but_no_false_alarm() -> None:
    c = confusion([1, 1, 2, 2], [1, 0, 2, 0])
    assert c.iou(1) == pytest.approx(0.5)  # TP 1, FN 1
    assert c.iou(2) == pytest.approx(0.5)
    assert c.false_positive(1) == 0
    assert c.summary(["", "a", "b"])["no_prediction_share"] == pytest.approx(0.5)


def test_absent_class_is_left_out_of_the_mean() -> None:
    c = confusion([1, 1], [1, 1], n=4)
    assert c.iou(3) is None
    assert c.f1(3) is None
    assert c.mean_iou() == pytest.approx(1.0)
    assert math.isnan(c.summary(["", "u", "l", "m", "h"])["IoU_m"])


def test_a_class_only_predicted_counts_with_iou_zero() -> None:
    c = confusion([1, 1], [1, 2])
    assert c.iou(2) == 0.0
    assert c.mean_iou() == pytest.approx(0.25)


def test_merge_equals_adding_everything_at_once() -> None:
    rng = np.random.default_rng(3)
    label, prediction = rng.integers(0, 5, 1000), rng.integers(0, 5, 1000)
    whole = Confusion(4)
    whole.add(label, prediction)
    parts = Confusion(4)
    for half in (slice(0, 400), slice(400, 1000)):
        part = Confusion(4)
        part.add(label[half], prediction[half])
        parts.merge(part)
    assert (parts.matrix == whole.matrix).all()


def test_only_ignore_gives_nan() -> None:
    c = confusion([0, 0], [1, 2])
    assert math.isnan(c.mean_iou())
    assert math.isnan(c.accuracy())


@pytest.mark.parametrize(("label", "prediction"), [([1, 2], [1]), ([3], [1]), ([1], [5])])
def test_bad_input(label: list[int], prediction: list[int]) -> None:
    with pytest.raises(ValueError):
        confusion(label, prediction)
