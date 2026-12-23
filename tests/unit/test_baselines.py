"""Baselines (T-3.3 to T-3.5) on synthetic chips. No network."""

import csv
import io

import numpy as np
import pytest

from terrascan.ml import baselines as bl
from terrascan.ml.dataset import Chip
from terrascan.pipeline.indices import HIGH, LOW, MODERATE, UNBURNED

NAN = np.nan


def chip(dnbr: list[float], labels: list[int], vh_ratio: list[float] | None = None) -> Chip:
    n = len(dnbr)
    optical = np.zeros((25, 1, n), np.float32)
    optical[bl.DNBR, 0] = dnbr
    optical[0, 0] = np.linspace(0.01, 0.2, n)  # one more feature that varies
    radar = np.zeros((6, 1, n), np.float32)
    radar[bl.VH_RATIO, 0] = vh_ratio if vh_ratio is not None else [0.0] * n
    label = np.array([labels], np.uint8)
    return Chip(optical, radar, label, np.minimum(label, 2), np.zeros((1, n), np.bool_))


def test_dnbr_prediction() -> None:
    c = chip([0.0, 0.2, 0.5, 0.9, NAN], [1, 2, 3, 4, 1])
    assert bl.dnbr_prediction(c).tolist() == [[UNBURNED, LOW, MODERATE, HIGH, 0]]


def test_radar_prediction_sides() -> None:
    ratio = np.array([-2.0, -0.5, 0.5, NAN], np.float32)
    assert bl.radar_prediction(ratio, -1.0, burned_below=True).tolist() == [2, 1, 1, 0]
    assert bl.radar_prediction(ratio, 0.0, burned_below=False).tolist() == [1, 1, 2, 0]


def test_tune_radar_finds_the_gap() -> None:
    rng = np.random.default_rng(0)
    unburned = rng.normal(0.0, 0.3, 5000).astype(np.float32)
    burned = rng.normal(-2.0, 0.3, 5000).astype(np.float32)
    tuned = bl.tune_radar(unburned, burned)
    assert tuned.burned_below
    assert -1.3 <= tuned.threshold <= -0.7
    assert tuned.mean_iou > 0.95
    rising = bl.tune_radar(unburned, -burned)  # burned now above
    assert not rising.burned_below


def test_tune_radar_counts_nan_as_a_miss() -> None:
    clean = bl.tune_radar(np.zeros(10, np.float32), np.full(10, -3, np.float32))
    holes = bl.tune_radar(np.zeros(10, np.float32), np.array([-3] * 5 + [NAN] * 5, np.float32))
    assert clean.mean_iou == pytest.approx(1.0)
    assert holes.mean_iou < clean.mean_iou


def test_tile_sample_is_balanced_usable_and_repeatable() -> None:
    c = chip([0.0] * 6 + [0.9] * 4 + [NAN], [1] * 6 + [4] * 4 + [4])
    features, labels = bl.tile_sample("a", c, per_class=3)
    assert sorted(labels.tolist()) == [1, 1, 1, 4, 4, 4]
    assert np.isfinite(features).all()
    again = bl.tile_sample("a", c, per_class=3)
    assert (again[0] == features).all()


def test_balance() -> None:
    features = np.arange(10, dtype=np.float32)[:, None]
    labels = np.array([1] * 8 + [2] * 2, np.uint8)
    f, lab = bl.balance(features, labels, per_class=3)
    assert np.bincount(lab).tolist() == [0, 3, 2]
    assert f.shape == (5, 1)


def test_forest_learns_dnbr_classes() -> None:
    rng = np.random.default_rng(1)
    dnbr = rng.uniform(-0.2, 1.0, 4000).astype(np.float32)
    truth = bl.dnbr_prediction(chip(dnbr.tolist(), [1] * 4000))[0]
    features = np.zeros((4000, 25), np.float32)
    features[:, bl.DNBR] = dnbr
    forest = bl.train_forest(features, truth)
    test = chip([0.0, 0.2, 0.5, 0.9, NAN], [1, 2, 3, 4, 1])
    assert bl.forest_prediction(forest, test).tolist() == [[1, 2, 3, 4, 0]]


def test_score_and_fire_table() -> None:
    chips = [
        ("a", chip([0.0, 0.9], [1, 4], [0.0, -3.0])),
        ("b", chip([0.9, NAN], [1, 2], [0.0, NAN])),
    ]
    scores = bl.score(
        chips,
        {"dnbr": bl.dnbr_prediction},
        {"radar": lambda c: bl.radar_prediction(c.radar[bl.VH_RATIO], -1.0, True)},
    )
    assert scores["dnbr"].by_fire["a"].mean_iou() == pytest.approx(1.0)
    assert scores["dnbr"].overall.matrix[1].tolist() == [0, 1, 0, 0, 1]
    assert scores["radar"].overall.matrix.tolist() == [[0, 0, 0], [0, 2, 0], [1, 0, 1]]
    rows = list(csv.DictReader(io.StringIO(bl.fire_table(scores["dnbr"], bl.OPTICAL_NAMES))))
    assert [r["fire"] for r in rows] == ["a", "b"]
    assert rows[1]["labelled_pixels"] == "2"
