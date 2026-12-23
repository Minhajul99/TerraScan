"""Hand check sampling and scoring (T-3.6)."""

import csv
from pathlib import Path

import numpy as np
import pytest

from terrascan.labels import handcheck as hc


def test_choose_fires_prefers_kingston_and_other_ecozones() -> None:
    fires = {
        "2025_684": ("Boreal Shield", 9500.0),
        "big_boreal": ("Boreal Shield", 20000.0),
        "big_taiga": ("Taiga Shield", 15000.0),
        "small_taiga": ("Taiga Shield", 100.0),
    }
    assert hc.choose_fires(fires) == ["2025_684", "big_taiga", "big_boreal"]
    assert hc.choose_fires({"a": ("X", 1.0)}) == ["a"]


def test_sample_pixels_only_labelled_and_repeatable() -> None:
    labels = {
        "t1": np.array([[0, 1], [2, 0]], np.uint8),
        "t2": np.array([[0, 0], [0, 4]], np.uint8),
    }
    pixels = hc.sample_pixels("f", labels, count=10)
    assert len(pixels) == 3  # only 3 labelled pixels exist
    assert all(labels[p.tile][p.row, p.col] == p.label > 0 for p in pixels)
    assert hc.sample_pixels("f", labels, count=2) == hc.sample_pixels("f", labels, count=2)
    assert hc.sample_pixels("f", {"t": np.zeros((2, 2), np.uint8)}) == []


def rows(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    return [{"label": a, "checked": b} for a, b in pairs]


def test_agreement() -> None:
    result = hc.agreement(
        rows(
            ("high", "high"),
            ("high", "moderate"),
            ("unburned", "unburned"),
            ("low", "unburned"),
            ("moderate", "unsure"),
            ("low", ""),
        )
    )
    assert result["counted"] == 4
    assert result["agreement"] == pytest.approx(0.5)
    assert result["burned_or_not_agreement"] == pytest.approx(0.75)
    assert result["by_label"] == {"high": "1/2", "low": "0/1", "unburned": "1/1"}


def test_agreement_rejects_unknown_classes() -> None:
    with pytest.raises(ValueError, match="unknown"):
        hc.agreement(rows(("high", "burnt")))


def test_write_sheet(tmp_path: Path) -> None:
    pixels = [hc.Pixel("f", "32622-0001-0002", 3, 4, 2)]
    hc.write_sheet(tmp_path / "s.csv", pixels, [(-53.1, 47.9)])
    with (tmp_path / "s.csv").open(encoding="utf-8") as file:
        row = next(csv.DictReader(file))
    assert row["label"] == "low"
    assert row["lat"] == "47.900000"
    assert row["checked"] == ""
