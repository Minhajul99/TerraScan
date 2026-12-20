"""Build the golden fixtures from real Kingston scenes. Run by hand, never by pytest.

    python tests/golden/build_fixtures.py

Needs the network. Rebuild only when the pipeline output is meant to change, bump
PIPELINE_VERSION in the same change, and look at what moved before committing.
"""

from datetime import date
from pathlib import Path

import numpy as np

from terrascan.grid.tiling import TileId
from terrascan.pipeline import s1, s2
from terrascan.pipeline.source import PlanetaryComputerSource, tile_geobox

TILE = TileId(32622, 133, 2071)
WINDOWS = {
    "pre": (date(2025, 6, 19), date(2025, 8, 2)),
    "post": (date(2025, 8, 25), date(2025, 9, 24)),
}
SIZE = 32
MAX_SCENES = 4


def main() -> None:
    folder = Path(__file__).parent
    source = PlanetaryComputerSource()
    geobox = tile_geobox(TILE)
    optical = {w: source.load_s2(geobox, *d) for w, d in WINDOWS.items()}
    radar = {w: source.load_s1(geobox, *d) for w, d in WINDOWS.items()}

    # The patch where the burn edge is sharpest: widest dNBR spread, seen in both windows.
    composites = {w: s2.composite(stack) for w, stack in optical.items()}
    change = composites["pre"].nbr() - composites["post"].nbr()
    corners = [(r, c) for r in range(0, 289, SIZE) for c in range(0, 289, SIZE)]
    row, col = max(corners, key=lambda rc: _spread(change[rc[0] : rc[0] + SIZE, rc[1] :][:, :SIZE]))
    patch = (slice(None), slice(row, row + SIZE), slice(col, col + SIZE))
    print("patch", row, col)

    s2_arrays: dict[str, np.ndarray] = {}
    for window, stack in optical.items():
        # Newest scenes, so the fixture stays small but keeps cloudy ones.
        small = s2.S2Stack(
            {b: v[patch][-MAX_SCENES:] for b, v in stack.bands.items()},
            stack.scl[patch][-MAX_SCENES:],
            stack.offsets[-MAX_SCENES:],
            stack.times[-MAX_SCENES:],
        )
        result = s2.composite(small)
        s2_arrays[f"{window}_dn"] = np.stack([small.bands[b] for b in s2.BANDS])
        s2_arrays[f"{window}_scl"] = small.scl
        s2_arrays[f"{window}_offsets"] = small.offsets
        s2_arrays[f"{window}_times"] = np.array([t.isoformat() for t in small.times])
        s2_arrays[f"{window}_expected"] = np.stack([result.bands[b] for b in s2.BANDS])
        s2_arrays[f"{window}_expected_count"] = result.obs_count
        s2_arrays[f"{window}_expected_smoke"] = result.smoke_suspect
    np.savez_compressed(folder / "kingston_s2.npz", **s2_arrays)

    s1_arrays: dict[str, np.ndarray] = {}
    small_radar = {}
    for window, passes in radar.items():
        small_radar[window] = s1.S1Stack(
            {b: v[patch] for b, v in passes.bands.items()}, passes.orbits, passes.times
        )
        s1_arrays[f"{window}_linear"] = np.stack([v[patch] for v in passes.bands.values()])
        s1_arrays[f"{window}_orbits"] = np.array(passes.orbits)
        s1_arrays[f"{window}_times"] = np.array([t.isoformat() for t in passes.times])
    expected = s1.change(small_radar["pre"], small_radar["post"])
    s1_arrays["expected_ratio"] = np.stack([expected.log_ratio(b) for b in ("vv", "vh")])
    np.savez_compressed(folder / "kingston_s1.npz", **s1_arrays)


def _spread(values: np.ndarray) -> float:
    if np.isnan(values).any():
        return -1.0
    low, high = np.percentile(values, [10, 90])
    return float(high - low)


if __name__ == "__main__":
    main()
