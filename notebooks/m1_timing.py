"""M1 data spike: time one tile end to end (T-1.7, gate G1).

    python notebooks/m1_timing.py

Loads and composites S2 and S1 for the pre and post windows, with halo, for 10 tiles of the
Kingston fire, one tile after another. Run it with nothing else using the network.
Spike code: nothing may import this file.
"""

import json
import time
from datetime import date
from pathlib import Path

import geopandas as gpd
import numpy as np

from terrascan.grid.tiling import tiles_covering
from terrascan.pipeline import s1, s2
from terrascan.pipeline.source import PlanetaryComputerSource, tile_geobox

ROOT = Path(__file__).resolve().parents[1]
NBAC = ROOT / "data/raw/nbac_2025/NBAC_2025_20260513.zip"
PRE = (date(2025, 6, 19), date(2025, 8, 2))
POST = (date(2025, 8, 25), date(2025, 9, 24))


def main():
    nbac = gpd.read_file(f"zip://{NBAC}").set_index("GID").to_crs(4326)
    cover = tiles_covering(nbac.geometry["2025_684"])
    picks = [cover.tiles[i] for i in np.linspace(0, len(cover.tiles) - 1, 10).round().astype(int)]
    source = PlanetaryComputerSource()
    rows = []
    for tile in picks:
        geobox = tile_geobox(tile)
        t0 = time.perf_counter()
        optical = [source.load_s2(geobox, *window) for window in (PRE, POST)]
        t1 = time.perf_counter()
        radar = [source.load_s1(geobox, *window) for window in (PRE, POST)]
        t2 = time.perf_counter()
        pre, post = (s2.composite(stack) for stack in optical)
        change = pre.nbr() - post.nbr()
        s1.change(*radar)
        t3 = time.perf_counter()
        rows.append({"tile": str(tile), "s2_fetch": t1 - t0, "s1_fetch": t2 - t1, "compute": t3 - t2,
                     "total": t3 - t0, "scenes": [len(x.times) for x in (*optical, *radar)],
                     "valid_pct": round(100 * float(np.isfinite(change).mean()), 1)})
        print(rows[-1], flush=True)
    summary = {
        part: {f"p{q}": round(float(np.percentile([r[part] for r in rows], q)), 1) for q in (50, 90, 100)}
        for part in ("s2_fetch", "s1_fetch", "compute", "total")
    }
    print(len(cover.tiles), "tiles cover the fire")
    print(json.dumps(summary, indent=2))
    out = ROOT / "data/interim/m1/timing.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"tiles": rows, "summary": summary}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
