# Region boundaries

| File | Content | Used for |
|------|---------|----------|
| `canada_buffer_5km.geojson` | Canada (all provinces and territories, dissolved), grown by 5 km | `outside_region` check on job polygons (spec §10.1) |
| `nl.geojson` | Newfoundland and Labrador (PRUID 10) | Which fires are test-only (spec §6.4, ADR 0005) |

Both are GeoJSON in lon/lat (EPSG:4326), one feature each. Code: `terrascan/grid/region.py`.

## Source

- **Product:** Statistics Canada, 2021 Census, Boundary files, Provinces/territories, cartographic boundary file (shoreline-clipped), English, Shapefile: `lpr_000b21a_e.zip`.
- **Download:** <https://www12.statcan.gc.ca/census-recensement/2021/geo/sip-pis/boundary-limites/files-fichiers/lpr_000b21a_e.zip>
- **Reference date:** 2021.
- **Source file sha256:** recorded in each GeoJSON's `source_sha256` property.

## Licence

[Statistics Canada Open Licence](https://www.statcan.gc.ca/en/reference/licence). Attribution:

> Source: Statistics Canada, 2021 Census, Boundary files, Provinces/territories. Reproduced and distributed on an "as is" basis with the permission of Statistics Canada. Adapted by TerraScan (dissolved, buffered, simplified, reprojected). This does not constitute an endorsement by Statistics Canada of this product.

## How the files are built

1. Read the provinces in their source CRS, Statistics Canada Lambert (EPSG:3347). Units are metres.
2. **Canada:** simplify each province by 200 m, buffer each polygon part by 5400 m, union them, then simplify by 200 m again (topology kept). Each simplify pass can pull the edge in by up to 200 m, so the edge is at least 5 km out from the shoreline in EPSG:3347 metres. Lambert scale error across Canada makes the true distance differ by a few percent.
3. **NL:** the PRUID 10 polygon, without islands smaller than 1 km², simplified by 250 m. Spec §6.2 only selects fires of at least 1 km², so no selected fire fits on a dropped island. This is enough to test whether a fire's centroid is in NL, and it keeps the file under the 1 MB pre-commit limit.
4. Reproject to EPSG:4326 and round coordinates to 1e-6° (about 0.1 m).

## Rebuild

The StatCan site blocks scripted downloads with a browser security check, so download the zip in a browser from the link above.

```
# put the zip in data/raw/statcan_lpr_2021/ (gitignored), then:
python -m terrascan.grid.region data/raw/statcan_lpr_2021/lpr_000b21a_e.zip
pytest tests/unit/test_region.py
```

Changing these files changes which jobs are accepted and which fires are test-only. Once splits are frozen (T-2.5), a rebuild needs a check that no fire changes split.

## Known limits

- The Quebec–Labrador border follows the 1927 Privy Council line, as StatCan draws it. Quebec does not officially recognise it. For TerraScan this only matters for fires right on that border.
- `nl.geojson` is the shoreline-clipped land area. A coastal fire whose centroid falls on water may be outside it. T-2.5 must handle this, for example by assigning such a fire to the nearest province.
