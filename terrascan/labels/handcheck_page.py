"""Page for the hand check of label pixels (spec §9.2, T-3.6).

    python -m terrascan.labels.handcheck_page          # after: handcheck sample
    python -m terrascan.labels.handcheck_page 1 101    # only these places, to try it

It draws every place of the sheet again, larger, and writes data/interim/handcheck/check.html.
The page shows a sharp photo with its date, and the Sentinel-2 images from before the fire and from
the next summer, in natural colours and in infrared. It does not show the label. The answers stay
in the browser until the person saves them as checked.csv (columns id and checked).

The infrared view uses B08, which the labels use too. So it helps to see a burn, but it is not a
separate source.

A stopped run goes on where it was. Delete the pictures (*.jpg) to draw them again.
"""

import csv
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path

import httpx
import numpy as np
from numpy.typing import NDArray

from terrascan.labels.handcheck import OUT_DIR, SHEET

VIEW_PX = 64  # 640 m
SCALE = 7
TEMPLATE = Path(__file__).with_name("handcheck_page.html")
ESRI = "https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer"
VIEWS = {"natural": ("B04", "B03", "B02"), "infrared": ("B08", "B04", "B03")}


def centred(image: NDArray[np.float32], row: int, col: int, halo: int) -> NDArray[np.float32]:
    """The VIEW_PX square around a pixel of a tile, from an image of the tile plus its halo."""
    half = VIEW_PX // 2
    if halo < half:
        raise ValueError(f"the halo has to be at least {half} pixels")
    top, left = row + halo - half, col + halo - half
    return image[top : top + VIEW_PX, left : left + VIEW_PX]


def stretch(
    before: NDArray[np.float32], after: NDArray[np.float32]
) -> tuple[NDArray[np.uint8], NDArray[np.uint8]]:
    """Both images with more contrast, by the same rule, so that a change stays visible."""
    both = np.concatenate([before.reshape(-1, 3), after.reshape(-1, 3)])
    both = both[(both > 0).all(axis=1)]
    if len(both) == 0:
        return np.zeros(before.shape, np.uint8), np.zeros(after.shape, np.uint8)
    low, high = np.percentile(both, (1, 99), axis=0)
    span = np.maximum(high - low, 0.02)

    def draw(image: NDArray[np.float32]) -> NDArray[np.uint8]:
        shown = np.clip((np.nan_to_num(image) - low) / span, 0, 1) ** 0.8
        return np.asarray((shown * 255).round(), dtype=np.uint8)

    return draw(before), draw(after)


def photo_age(taken: date | None, pre_end: date, next_summer: date) -> str:
    """Whether the sharp photo shows the ground before or after the fire."""
    if taken is None:
        return "date unknown"
    if taken <= pre_end:
        return "before the fire"
    return "after the fire" if taken >= next_summer else "in the year of the fire"


def parse_photo_date(answer: Mapping[str, object]) -> date | None:
    """The date of the sharpest photo in an answer of Esri's identify service."""
    results = answer.get("results")
    for result in results if isinstance(results, list) else []:
        text = str(result.get("attributes", {}).get("DATE (YYYYMMDD)", ""))
        if len(text) == 8 and text.isdigit():
            return datetime.strptime(text, "%Y%m%d").date()
    return None


def photo_date(lat: float, lon: float) -> date | None:  # pragma: no cover - network
    d = 0.002
    query = {
        "f": "json",
        "geometry": json.dumps({"x": lon, "y": lat}),
        "geometryType": "esriGeometryPoint",
        "sr": "4326",
        "tolerance": "1",
        "mapExtent": f"{lon - d},{lat - d},{lon + d},{lat + d}",
        "imageDisplay": "600,600,96",
        "returnGeometry": "false",
        "layers": "all",
    }
    try:
        answer = httpx.get(f"{ESRI}/identify", params=query, timeout=30)
        return parse_photo_date(answer.raise_for_status().json())
    except (httpx.HTTPError, ValueError):
        return None


def draw_places(rows: Sequence[Mapping[str, str]]) -> list[dict[str, str]]:  # pragma: no cover
    """Write the four views of every place, and return what the page needs to know."""
    from concurrent.futures import ThreadPoolExecutor

    from PIL import Image

    from terrascan.grid.tiling import TileId
    from terrascan.labels.chips import CHIPS_DIR
    from terrascan.pipeline import s2
    from terrascan.pipeline.source import PlanetaryComputerSource, tile_geobox

    halo = VIEW_PX // 2
    source = PlanetaryComputerSource(s2_bands=("B02", "B03", "B04", "B08"))
    by_tile: dict[tuple[str, str], list[Mapping[str, str]]] = {}
    for r in rows:
        by_tile.setdefault((r["fire"], r["tile"]), []).append(r)

    def one_tile(key: tuple[str, str]) -> list[dict[str, str]]:
        fire, name = key
        tile = TileId.parse(name)
        summary = json.loads((CHIPS_DIR / fire / f"{name}.json").read_text())
        windows = [
            [date.fromisoformat(d) for d in summary[w].split("/")]
            for w in ("pre_window", "extended_window")
        ]
        box = tile_geobox(tile, halo_px=halo)
        names = [f"{view}-{when}" for view in VIEWS for when in ("before", "after")]
        files = [OUT_DIR / f"{int(r['id']):03d}-{n}.jpg" for r in by_tile[key] for n in names]
        drawn = all(f.exists() for f in files)  # from a run that was stopped
        both = (
            []
            if drawn
            else [s2.composite(source.load_s2(box, start, end)) for start, end in windows]
        )
        places = []
        for r in by_tile[key]:
            row, col = int(r["row"]), int(r["col"])
            for view, bands in () if drawn else VIEWS.items():
                crops = [
                    centred(np.stack([c.reflectance(b) for b in bands], -1), row, col, halo)
                    for c in both
                ]
                for when, image in zip(("before", "after"), stretch(*crops), strict=True):
                    size = (VIEW_PX * SCALE, VIEW_PX * SCALE)
                    Image.fromarray(image).resize(size, Image.Resampling.BICUBIC).save(
                        OUT_DIR / f"{int(r['id']):03d}-{view}-{when}.jpg", quality=92
                    )
            taken = photo_date(float(r["lat"]), float(r["lon"]))
            places.append(
                {
                    "id": r["id"],
                    "lat": r["lat"],
                    "lon": r["lon"],
                    "taken": taken.isoformat() if taken else "",
                    "age": photo_age(taken, windows[0][1], windows[1][0]),
                }
            )
        print(f"{fire} {name}: {len(places)} places", flush=True)
        return places

    with ThreadPoolExecutor(6) as pool:
        found = [p for places in pool.map(one_tile, by_tile) for p in places]
    return sorted(found, key=lambda p: int(p["id"]))


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - network
    wanted = set(sys.argv[1:] if argv is None else argv)
    with SHEET.open(encoding="utf-8") as file:
        rows = [r for r in csv.DictReader(file) if not wanted or r["id"] in wanted]
    places = draw_places(rows)
    page = TEMPLATE.read_text(encoding="utf-8").replace("/*PLACES*/[]", json.dumps(places))
    target = OUT_DIR / ("check.html" if not wanted else "try.html")
    target.write_text(page, encoding="utf-8")
    print(f"{len(places)} places: {target}")


if __name__ == "__main__":  # pragma: no cover
    main()
