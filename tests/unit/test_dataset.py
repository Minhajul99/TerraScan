"""Chip reading, input features and training statistics (ADR 0019). No network."""

from pathlib import Path

import numpy as np
import pytest

from terrascan.ml import normalise
from terrascan.ml.dataset import load_chip, reflectance
from terrascan.pipeline.features import (
    OPTICAL_CHANNELS,
    RADAR_CHANNELS,
    optical_features,
    radar_features,
)
from terrascan.pipeline.s2 import BANDS

NAN = np.nan


def test_channel_names() -> None:
    assert len(OPTICAL_CHANNELS) == 25
    assert OPTICAL_CHANNELS[-5:] == ("NDVI_pre", "NDVI_post", "NBR_pre", "NBR_post", "dNBR")
    assert RADAR_CHANNELS == ("VV_pre", "VH_pre", "VV_post", "VH_post", "VV_ratio", "VH_ratio")


def bands(**values: float) -> np.ndarray:
    out = np.full((len(BANDS), 1, 1), 0.05, np.float32)
    for name, value in values.items():
        out[BANDS.index(name)] = value
    return out


def test_optical_features() -> None:
    pre = bands(B04=0.04, B08=0.30, B12=0.10)
    post = bands(B04=0.06, B08=0.15, B12=0.20)
    features = optical_features(pre, post)
    assert features.shape == (25, 1, 1)
    assert features[:10, 0, 0] == pytest.approx(pre[:, 0, 0])
    assert features[10:20, 0, 0] == pytest.approx(post[:, 0, 0])
    nbr_pre, nbr_post = 0.2 / 0.4, -0.05 / 0.35
    expected = [0.26 / 0.34, 0.09 / 0.21, nbr_pre, nbr_post, nbr_pre - nbr_post]
    assert features[20:, 0, 0] == pytest.approx(expected, abs=1e-5)


def test_radar_features() -> None:
    pre = np.array([[[-10.0]], [[-16.0]]], np.float32)
    post = np.array([[[-9.0]], [[NAN]]], np.float32)
    features = radar_features(pre, post)
    assert features[:4, 0, 0].tolist()[:3] == [-10.0, -16.0, -9.0]
    assert features[4, 0, 0] == pytest.approx(1.0)
    assert np.isnan(features[5, 0, 0])


@pytest.mark.parametrize("function", [optical_features, radar_features])
def test_features_check_shapes(function: object) -> None:
    with pytest.raises(ValueError, match="expected"):
        function(np.zeros((3, 1, 1), np.float32), np.zeros((3, 1, 1), np.float32))  # type: ignore[operator]


def test_reflectance_marks_missing_views() -> None:
    stored = np.full((10, 1, 2), 1500, np.uint16)
    values = reflectance(stored, np.array([[2, 0]], np.uint8))
    assert values[0, 0, 0] == pytest.approx(0.15)
    assert np.isnan(values[:, 0, 1]).all()


def write_chip(path: Path, label: int = 2) -> None:
    shape = (4, 4)
    np.savez_compressed(
        path,
        s2_pre=np.full((10, *shape), 2000, np.uint16),
        s2_post=np.full((10, *shape), 1000, np.uint16),
        s2_pre_views=np.full(shape, 3, np.uint8),
        s2_post_views=np.full(shape, 2, np.uint8),
        s2_pre_smoke=np.zeros(shape, np.bool_),
        s2_post_smoke=np.zeros(shape, np.bool_),
        s1_pre_db=np.full((2, *shape), -12, np.float16),
        s1_post_db=np.full((2, *shape), -14, np.float16),
        label_optical=np.full(shape, label, np.uint8),
        label_radar=np.full(shape, 2, np.uint8),
    )


def test_load_chip(tmp_path: Path) -> None:
    write_chip(tmp_path / "a.npz")
    chip = load_chip(tmp_path / "a.npz")
    assert chip.optical.shape == (25, 4, 4)
    assert chip.radar.shape == (6, 4, 4)
    assert chip.optical[0, 0, 0] == pytest.approx(0.2)
    assert chip.radar[4, 0, 0] == pytest.approx(-2.0)
    assert chip.label_optical[0, 0] == 2


def test_chips_are_never_unpickled(tmp_path: Path) -> None:
    np.savez(tmp_path / "bad.npz", s2_pre=np.array([object()], dtype=object))
    with pytest.raises(ValueError, match="pickle"):
        load_chip(tmp_path / "bad.npz")


def test_channel_stats_skip_nan() -> None:
    stats = normalise.ChannelStats(2)
    stats.add(np.array([[[1.0, 3.0]], [[NAN, 5.0]]], np.float32))
    stats.add(np.array([[[5.0, 7.0]], [[NAN, NAN]]], np.float32))
    assert stats.mean() == pytest.approx([4.0, 5.0])
    assert stats.std() == pytest.approx([np.std([1, 3, 5, 7]), 0.0])
    assert stats.count.tolist() == [4, 1]


def test_class_weights() -> None:
    assert normalise.class_weights([500, 100, 400, 200, 0]) == [0.0, 2.0, 0.5, 1.0, 0.0]
    assert normalise.class_weights([5, 0, 0]) == [0.0, 0.0, 0.0]


def test_gather_and_json(tmp_path: Path) -> None:
    for n, label in enumerate([1, 2, 2]):
        write_chip(tmp_path / f"{n}.npz", label)
    stats = normalise.gather(sorted(tmp_path.glob("*.npz")), workers=2)
    assert stats.tiles == 3
    assert stats.optical_counts.tolist() == [0, 16, 32, 0, 0]
    result = normalise.as_json(stats, "abc")
    assert result["optical"]["mean"][0] == pytest.approx(0.2)
    assert result["optical"]["std"][0] == pytest.approx(0.0, abs=1e-6)
    assert result["class_weights"]["optical"] == [0.0, 1.5, 0.75, 0.0, 0.0]
    assert result["split_tiles_sha256"] == "abc"
