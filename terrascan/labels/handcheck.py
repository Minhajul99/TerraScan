"""Hand check of label pixels (spec §9.2, T-3.6).

    python -m terrascan.labels.handcheck sample   # pick the pixels and draw a picture of each
    python -m terrascan.labels.handcheck score    # agreement rate, once the sheet is filled in

`sample` picks 100 random labelled pixels in each of 3 NL test fires. It writes
data/interim/handcheck/sheet.csv and one picture per pixel: the pre and next-summer images
around the pixel, and its label. A person compares each pixel with a high-resolution basemap
at the given coordinates and writes the class they see in the `checked` column (unburned,
low, moderate, high, or unsure). `score` then gives the agreement rate. The page that
`terrascan.labels.handcheck_page` makes is easier to judge on, and it hides the labels.
"""

import argparse
import csv
import hashlib
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "interim" / "handcheck"
SHEET = OUT_DIR / "sheet.csv"

KINGSTON = "2025_684"
PER_FIRE = 100
SEED = "terrascan-handcheck-1"
CROP_PX = 64
CLASS_NAMES = ("ignore", "unburned", "low", "moderate", "high")
NOT_COUNTED = {"", "unsure"}


@dataclass(frozen=True)
class Pixel:
    fire: str
    tile: str
    row: int
    col: int
    label: int


def choose_fires(test_fires: Mapping[str, tuple[str, float]]) -> list[str]:
    """Kingston, then the largest test fire of each other ecozone, up to three fires.

    test_fires: fire -> (ecozone, area in ha).
    """
    chosen = [KINGSTON] if KINGSTON in test_fires else []
    used = {test_fires[f][0] for f in chosen}
    for fire, (ecozone, _) in sorted(test_fires.items(), key=lambda kv: -kv[1][1]):
        if len(chosen) == 3:
            break
        if fire not in chosen and ecozone not in used:
            chosen.append(fire)
            used.add(ecozone)
    for fire, _ in sorted(test_fires.items(), key=lambda kv: -kv[1][1]):
        if len(chosen) == 3:
            break
        if fire not in chosen:
            chosen.append(fire)
    return chosen


def sample_pixels(
    fire: str, labels: Mapping[str, NDArray[np.uint8]], count: int = PER_FIRE
) -> list[Pixel]:
    """count random labelled pixels over the fire's tiles, the same in every run."""
    tiles = sorted(labels)
    sizes = [int((labels[t] > 0).sum()) for t in tiles]
    total = sum(sizes)
    if total == 0:
        return []
    rng = np.random.default_rng(int(hashlib.sha256(f"{SEED}|{fire}".encode()).hexdigest()[:8], 16))
    picks = np.sort(rng.choice(total, min(count, total), replace=False))
    pixels, start = [], 0
    for tile, size in zip(tiles, sizes, strict=True):
        inside = picks[(picks >= start) & (picks < start + size)] - start
        rows, cols = np.nonzero(labels[tile] > 0)
        for n in inside:
            r, c = int(rows[n]), int(cols[n])
            pixels.append(Pixel(fire, tile, r, c, int(labels[tile][r, c])))
        start += size
    return pixels


def agreement(rows: Sequence[Mapping[str, str]]) -> dict[str, object]:
    """Share of checked pixels whose label matches what the person saw, overall and by class.

    Rows marked unsure or left empty are not counted. Burned or not is also given, because
    the line between two burned classes is the hardest to see.
    """
    counted = [r for r in rows if r["checked"].strip().lower() not in NOT_COUNTED]
    unknown = {r["checked"] for r in counted} - set(CLASS_NAMES[1:])
    if unknown:
        raise ValueError(f"unknown classes in the sheet: {sorted(unknown)}")

    def burned(name: str) -> bool:
        return name != "unburned"

    same = [r["label"] == r["checked"].strip().lower() for r in counted]
    same_burn = [burned(r["label"]) == burned(r["checked"].strip().lower()) for r in counted]
    per_class = Counter(r["label"] for r in counted)
    hits = Counter(r["label"] for r, ok in zip(counted, same, strict=True) if ok)
    return {
        "rows": len(rows),
        "counted": len(counted),
        "agreement": sum(same) / len(counted) if counted else float("nan"),
        "burned_or_not_agreement": sum(same_burn) / len(counted) if counted else float("nan"),
        "by_label": {c: f"{hits[c]}/{n}" for c, n in sorted(per_class.items())},
    }


def write_sheet(path: Path, pixels: Sequence[Pixel], lonlat: Sequence[tuple[float, float]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["id", "fire", "tile", "row", "col", "lat", "lon", "label", "checked"])
        for n, (p, (lon, lat)) in enumerate(zip(pixels, lonlat, strict=True), start=1):
            writer.writerow(
                [
                    n,
                    p.fire,
                    p.tile,
                    p.row,
                    p.col,
                    f"{lat:.6f}",
                    f"{lon:.6f}",
                    CLASS_NAMES[p.label],
                    "",
                ]
            )


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - chips and network
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("step", choices=["sample", "score"])
    args = parser.parse_args(argv)
    if args.step == "score":
        with SHEET.open(encoding="utf-8") as file:
            print(agreement(list(csv.DictReader(file))))
        return
    draw_sample()


def draw_sample() -> None:  # pragma: no cover - chips and network
    import json
    from datetime import date

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from pyproj import Transformer

    from terrascan.grid.tiling import PIXEL_SIZE_M, TileId, tile_bounds
    from terrascan.labels import chips, splits
    from terrascan.labels.chips import SELECTION_FILE
    from terrascan.pipeline import s2
    from terrascan.pipeline.source import PlanetaryComputerSource, tile_geobox

    with SELECTION_FILE.open(encoding="utf-8") as file:
        info = {r["source_id"]: (r["ecozone"], float(r["area_ha"])) for r in csv.DictReader(file)}
    tiles_of: dict[str, list[str]] = {}
    for t in splits.read_tiles():
        if t.split == splits.TEST:
            tiles_of.setdefault(t.fire, []).append(t.tile)
    fires = choose_fires({f: info[f] for f in tiles_of})
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    source = PlanetaryComputerSource(s2_bands=("B02", "B03", "B04"))
    pixels: list[Pixel] = []
    lonlat: list[tuple[float, float]] = []
    for fire in fires:
        stored = {
            t: dict(np.load(chips.CHIPS_DIR / fire / f"{t}.npz", allow_pickle=False))
            for t in tiles_of[fire]
        }
        chosen = sample_pixels(fire, {t: d["label_optical"] for t, d in stored.items()})
        extended_rgb: dict[str, NDArray[np.float32]] = {}
        for p in chosen:
            tile = TileId.parse(p.tile)
            if p.tile not in extended_rgb:
                summary = json.loads((chips.CHIPS_DIR / fire / f"{p.tile}.json").read_text())
                start, end = summary["extended_window"].split("/")
                view = s2.composite(
                    source.load_s2(
                        tile_geobox(tile, halo_px=0),
                        date.fromisoformat(start),
                        date.fromisoformat(end),
                    )
                )
                extended_rgb[p.tile] = np.stack(
                    [view.reflectance(b) for b in ("B04", "B03", "B02")], -1
                )
            pre = stored[p.tile]["s2_pre"]
            pre_rgb = np.stack([pre[2], pre[1], pre[0]], -1).astype(np.float32) * 1e-4
            r0 = min(max(p.row - CROP_PX // 2, 0), 256 - CROP_PX)
            c0 = min(max(p.col - CROP_PX // 2, 0), 256 - CROP_PX)
            window = (slice(r0, r0 + CROP_PX), slice(c0, c0 + CROP_PX))
            fig, axes = plt.subplots(1, 3, figsize=(9, 3.4))
            panels = [
                ("pre", pre_rgb[window]),
                ("next summer", extended_rgb[p.tile][window]),
                ("label", stored[p.tile]["label_optical"][window]),
            ]
            for ax, (title, image) in zip(axes, panels, strict=True):
                if title == "label":
                    ax.imshow(image, cmap="RdYlGn_r", vmin=0, vmax=4, interpolation="nearest")
                else:
                    ax.imshow(np.clip(np.nan_to_num(image) / 0.2, 0, 1) ** (1 / 1.4))
                ax.plot(p.col - c0, p.row - r0, "c+", markersize=14, markeredgewidth=2)
                ax.set_title(title)
                ax.set_axis_off()
            n = len(pixels) + 1
            fig.suptitle(f"#{n} {fire} label: {CLASS_NAMES[p.label]}")
            fig.tight_layout()
            fig.savefig(OUT_DIR / f"{n:03d}.png", dpi=80)
            plt.close(fig)
            minx, _, _, maxy = tile_bounds(tile)
            x = minx + (p.col + 0.5) * PIXEL_SIZE_M
            y = maxy - (p.row + 0.5) * PIXEL_SIZE_M
            lon, lat = Transformer.from_crs(tile.epsg, 4326, always_xy=True).transform(x, y)
            pixels.append(p)
            lonlat.append((lon, lat))
    write_sheet(SHEET, pixels, lonlat)
    print(f"{len(pixels)} pixels from {fires}: {SHEET}")


if __name__ == "__main__":  # pragma: no cover
    main()
