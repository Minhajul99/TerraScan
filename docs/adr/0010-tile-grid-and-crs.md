# ADR 0010: UTM tile grid and CRS

- Status: Accepted
- Date: 2026-12-16
- Spec: §4 (spatial reference and tile grid), §10.4 (caches)
- Code: `terrascan/grid/tiling.py`, tests in `tests/unit/test_grid.py`

## Context

Every job is split into tiles that are processed in parallel and cached. The cache only works if the same patch of ground always gets the same tile ID, so the grid must be fixed for the life of the project. Changing it later invalidates every cached result and every training chip.

Requirements:

- Training covers all of Canada (ADR 0004), which spans UTM zones 7 to 22.
- Sentinel-2 L2A and Sentinel-1 RTC are delivered in UTM at 10 m.
- The CNN needs square, undistorted pixels.
- Area statistics (km²) must be accurate.
- A job is at most 500 km², about 77 full tiles.

## Decision

- **CRS:** UTM on WGS84, northern hemisphere (EPSG:326xx). Each job uses the **zone of its polygon's centroid**, even where part of the polygon crosses into the next zone. Each training fire uses the zone of its own centroid.
- **Pixels:** 10 m.
- **Tiles:** 256 × 256 px = 2560 m, aligned to multiples of 2560 m in UTM easting and northing. This also keeps tiles on the Sentinel-2 10 m pixel grid.
- **Tile ID:** `{epsg}-{col:04d}-{row:04d}`, where `col = floor(x / 2560)` and `row = floor(y / 2560)`. Example: `32622-0125-2064`. IDs are computed, never stored up front.
- **Membership:** a tile belongs to a job if its interior overlaps the polygon. Tiles that only touch the polygon's edge are left out.
- **Cap:** at most 120 tiles per job. More raises `TooManyTilesError`.
- **Order:** tiles are listed by row, then column.

## Alternatives considered

- **One NL-centred Albers equal-area projection:** exact areas. Rejected: it cannot cover all of Canada, and every Sentinel scene would need reprojecting.
- **One Canada-wide projection (Canada Albers, Lambert):** one grid for the country. Rejected: strong shape distortion far from the central meridian (NL is about 40° east of it), and reprojection of all imagery.
- **Sentinel-2 MGRS tiles (110 km):** native to S2. Rejected: far too large to process in parallel or cache usefully, and they overlap.
- **Web Mercator (EPSG:3857) map tiles:** matches web maps. Rejected: large area distortion at Canadian latitudes (about 2× at 48°N, more in the north).

## Consequences

- Most tiles need no reprojection, because the imagery is already in that UTM zone.
- Area from pixel count (count × 100 m²) is within 0.1% inside a zone at Canadian latitudes. That's good enough, and the evaluation report says so.
- The same ground can have two tile IDs if two jobs pick different zones (polygons on either side of a zone border). The cache then misses but stays correct. This is rare.
- Tile ID strings are checked by a strict pattern. Southern-hemisphere and non-UTM codes are rejected.
- Changing anything here needs a new ADR that supersedes this one, plus a plan to rebuild the caches and training chips.
