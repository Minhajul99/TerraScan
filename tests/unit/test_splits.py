"""Splits (spec §6.4, ADR 0012, ADR 0019). Pure functions, then the frozen files."""

import csv
import tomllib
from collections import defaultdict
from pathlib import Path

import pytest
import shapely

from terrascan.labels import splits as sp

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(("n", "expected"), [(1, 0), (3, 0), (4, 1), (10, 2), (30, 5), (33, 5)])
def test_validation_count_rounds_half_up(n: int, expected: int) -> None:
    assert sp.round_half_up(sp.VALIDATION_SHARE * n) == expected


def fires() -> list[sp.SplitFire]:
    found = [sp.SplitFire(f"2020_{i}", "Boreal Shield", False) for i in range(10)]
    found += [sp.SplitFire(f"2021_{i}", "Prairies", False) for i in range(3)]
    found += [sp.SplitFire("2022_1", "Taiga Shield", True)]
    return found


def test_assign_fires() -> None:
    split = sp.assign_fires(fires())
    assert split["2022_1"] == sp.TEST
    boreal = [split[f"2020_{i}"] for i in range(10)]
    assert boreal.count(sp.VALIDATION) == 2
    assert [split[f"2021_{i}"] for i in range(3)] == [sp.TRAIN] * 3  # round(0.45) = 0
    assert sp.assign_fires(fires()) == split  # the same every time
    assert sp.assign_fires(fires(), seed="other") != split


NL_TILE = "32621-0100-2100"


def nl_fire() -> shapely.Geometry:
    return sp.tile_shape(NL_TILE).buffer(-100)  # a fire just inside the tile


def test_tiles_near_nl_fires_are_dropped() -> None:
    chips = {
        "nl": [NL_TILE],
        "near": ["32621-0102-2100"],  # one tile between: 2.6 km away
        "far": ["32621-0105-2100"],  # four tiles between: 10.3 km away
    }
    split = {"nl": sp.TEST, "near": sp.TRAIN, "far": sp.VALIDATION}
    kept, dropped = sp.assign_tiles(chips, split, nl_fire())
    assert [(t.fire, t.split) for t in kept] == [("far", sp.VALIDATION), ("nl", sp.TEST)]
    far = next(t for t in kept if t.fire == "far")
    assert far.nl_distance_km is not None
    assert sp.NL_BUFFER_KM <= far.nl_distance_km < 10.6
    assert dropped == {"shared_with_other_split": 0, "near_nl_fire": 1}


def test_a_shared_tile_stays_in_one_split_only() -> None:
    shared = "32621-0200-2100"
    chips = {"a": [shared, "32621-0201-2100"], "b": [shared], "c": [shared]}
    split = {"a": sp.TRAIN, "b": sp.VALIDATION, "c": sp.VALIDATION}
    kept, dropped = sp.assign_tiles(chips, split, nl_fire())
    assert sorted((t.fire, t.tile) for t in kept) == [
        ("a", "32621-0201-2100"),
        ("b", shared),
        ("c", shared),  # two fires of one split may share a tile
    ]
    assert dropped["shared_with_other_split"] == 1


def test_files_round_trip(tmp_path: Path) -> None:
    split = sp.assign_fires(fires())
    sp.write_splits(tmp_path / "s.toml", split, {"label_version": "1"}, {"near_nl_fire": 2})
    data = tomllib.loads((tmp_path / "s.toml").read_text(encoding="utf-8"))
    assert data["seed"] == sp.SEED
    assert data["label_version"] == "1"
    assert data["dropped_tiles"] == {"near_nl_fire": 2}
    assert {f for s in sp.SPLITS for f in data["fires"][s]} == set(split)
    tiles = [
        sp.SplitTile("a", "32621-0001-0001", sp.TRAIN, 12.5),
        sp.SplitTile("b", "x", sp.TEST, None),
    ]
    sp.write_tiles(tmp_path / "t.csv", tiles)
    assert sorted(sp.read_tiles(tmp_path / "t.csv"), key=lambda t: t.fire) == tiles


@pytest.mark.skipif(not sp.SPLITS_FILE.exists(), reason="splits not built yet")
def test_frozen_splits_keep_their_promises() -> None:
    data = tomllib.loads(sp.SPLITS_FILE.read_text(encoding="utf-8"))
    split_of: dict[str, str] = {}
    for split in sp.SPLITS:
        for fire in data["fires"][split]:
            assert fire not in split_of, f"{fire} is in two splits"
            split_of[fire] = split
    with (ROOT / "config" / "fire_selection.csv").open(encoding="utf-8") as file:
        in_nl = {r["source_id"]: r["in_nl"] == "1" for r in csv.DictReader(file)}
    for fire, split in split_of.items():
        assert (split == sp.TEST) == in_nl[fire], fire
    tile_splits: dict[str, set[str]] = defaultdict(set)
    for tile in sp.read_tiles():
        assert split_of[tile.fire] == tile.split
        tile_splits[tile.tile].add(tile.split)
        if tile.split != sp.TEST:
            assert tile.nl_distance_km is not None
            assert tile.nl_distance_km >= sp.NL_BUFFER_KM
    assert all(len(s) == 1 for s in tile_splits.values())
