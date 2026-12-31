# TerraScan v1 Specification

Status: Draft v0.2 (2026-12-13). Rewritten for proposal v2, "Rapid Post-Wildfire Damage and Recovery Mapping".
Source: [Project proposal](terrascan_proposal.pdf). This spec turns the proposal into decisions that can be built and tested. Where the proposal is silent or vague, this document decides. Decisions marked **[ADR]** get an Architecture Decision Record in `docs/adr/`.

## 1. Problem and goal

After a wildfire, people need to know quickly what burned, how badly, and which buildings and roads were affected. Ground checks are slow and unsafe while the fire and smoke last. During the August 2025 Kingston fire (Conception Bay North, NL), officials could not count destroyed structures for days. The final count was nearly 200 structures.

**Goal of v1:** a user picks a fire area (≤ 500 km², inside Canada) and pre-fire and post-fire date windows. Within minutes they get:

1. A **burn severity map** (unburned, low, moderate, high) from Sentinel-2.
2. An **early burned-area map** from Sentinel-1 radar, for when smoke or cloud block the optical images.
3. **Exposure:** buildings and roads inside the burned area, grouped by severity, reported as **"likely affected"**.
4. **Recovery:** NDVI and NBR inside the burned area, season by season, for the years after the fire.

TerraScan is a decision-support prototype. It does not replace official damage assessments.

## 2. Scope

### In scope (v1)

- Jobs anywhere in Canada (severity and radar burned area).
- Exposure analysis for NL only (building and road data loaded for NL; see §8.1).
- Model training on fires across Canada. **All NL fires are held out for testing.**
- Dates: 2017-04-01 onward.
- dNBR and Random Forest baselines. Optical U-Net (main) and radar U-Net.
- Tiled, queued, cached processing.
- Recovery time series.
- Grad-CAM on demand for one tile.
- Kingston 2025 case study.
- Time-to-first-estimate measurement.
- Azure deployment with GitHub Actions. Azure itself is set up by hand (ADR 0035).

### Non-goals (v1)

- Fire prediction or fire spread modelling.
- Live monitoring or alerts.
- House-level damage confirmation. The output says "likely affected", never "destroyed".
- Commercial high-resolution imagery. The fetch step is pluggable so it could be added later.
- Multi-region failover.

### Stretch (only after M9 passes)

- Radar–optical fusion model.
- Automatic monitoring of active fires.
- PDF damage reports.
- Plain-English search.
- Copernicus Data Space as a second image source for the newest scenes (§5.5).

## 3. Users and main flow

**Users:** emergency managers and municipalities, insurers, forestry teams, researchers. They understand maps, but not remote sensing.

**Main flow:**

1. User makes an account or signs in, on the page of Entra External ID. Without an account they see only the background map and a list of the options (ADR 0034).
2. User either picks a known fire from the fire list (NBAC/CNFDB, pre-fills the area and dates) or draws an area (a box or a free shape) and enters the fire start date.
3. The app suggests pre and post windows (§5.1). The user can adjust them. A season warning shows if needed.
4. User chooses sensors: optical, radar or both (default both).
5. User submits. The UI shows live tile progress (SSE).
6. Results: before/after true colour, severity map, radar burned map, a "best available" layer, the newest image date for each sensor, severity area stats, and a likely-affected assets table and map.
7. User can start a recovery analysis for a finished job and see the NDVI/NBR chart per year.
8. User can open Grad-CAM for one tile.

## 4. Spatial reference and tile grid  [ADR]

Training covers all of Canada, so a single NL-centred projection no longer works. Changing the grid later invalidates every cached result and training chip, so this decision is frozen in M0.

- **CRS:** UTM, WGS84 (EPSG:326xx, the northern hemisphere zones). Each job uses **the UTM zone of its polygon's centroid**. Each training fire uses the zone of its own centroid.
  - Reasons: Sentinel-2 and Sentinel-1 RTC are delivered in UTM, so most tiles need no reprojection. Pixels stay square and undistorted for the CNN.
  - Area error from the UTM scale factor is < 0.1% within a zone at Canadian latitudes. That is good enough, and it is documented in the ADR.
- **Pixel size:** 10 m. 20 m bands use bilinear resampling. SCL and masks use nearest-neighbour.
- **Tile size:** 256 × 256 px = 2560 m. Tiles are aligned to multiples of 2560 m in UTM easting and northing, which also keeps them on the Sentinel-2 10 m pixel grid.
- **Tile ID:** `{epsg}-{col:04d}-{row:04d}`, where `col = floor(easting / 2560)` and `row = floor(northing / 2560)`. Example: `32622-0128-2084`. IDs are computed, not stored up front.
- **Inference halo:** predict on 320 × 320 px (a 32 px halo) and keep the central 256 × 256.
- **Max job size:** 500 km² ≈ 77 full tiles. The hard cap is 120 tiles.

## 5. Imagery, windows and freshness

### 5.1 Windows

A job has a **pre window** and a **post window**, each given as `[start, end]` dates and each 5–60 days long.

**Default suggestion, given a fire start date S and (optionally) an end date E:**

| Window | Default |
|--------|---------|
| Pre | [S − 45 d, S − 1 d] |
| Post (rapid estimate) | [max(S, today − 20 d), today] while the fire is active. Once E is known: [E, E + 30 d]. |

**Season rule:**

- Seasons by month: Winter (Nov–Apr), Spring (May), Summer (Jun–Sep), Autumn (Oct).
- If the pre and post windows are in different seasons, the API returns `season_mismatch: true`. The UI then offers to move the pre window to **the post window's dates in the previous year** (or the latest year that is before the fire), which the proposal calls for. A window's season is the season of its middle day (ADR 0017). The API applies the same rule to windows that the user changed (`/windows/suggest` with `pre` and `post`).
- If either window is in Winter, an extra warning says that snow and frozen ground make results unreliable.

**Fallback:** if a pre window tile has on average < 1 clear Sentinel-2 observation per pixel, the worker retries with the same dates in the previous year. It records `pre_fallback=true` on the tile.

### 5.2 Sentinel-2 composite  [ADR]

1. STAC search on `sentinel-2-l2a` (Planetary Computer), tile + halo footprint, window dates, `eo:cloud_cover < 80`.
2. **Harmonise:** for `s2:processing_baseline >= 04.00`, subtract 1000 from the reflectance DN. Clip at 0.
3. **SCL cloud mask:** drop classes 0, 1, 3, 8, 9 and 10. Keep 11 (snow), which the season rule handles.
4. Per-band median, plus a valid observation count band. 0 observations = nodata.
5. Bands: B02, B03, B04, B05, B06, B07, B08, B8A, B11, B12. Stored as uint16 with scale 1e-4 and nodata 0.
6. **Smoke** (ADR 0015): the SCL often misses smoke. A view with B02 reflectance > 0.10 counts as smoky. The test runs on each scene, before the median. Smoky views are left out when the pixel has a smoke-free view. Otherwise they are used and the pixel is marked `smoke_suspect`, which excludes it from the optical severity, and radar is used there instead (§7.5).

### 5.3 Sentinel-1 composite  [ADR]

- Collection: `sentinel-1-rtc` on Planetary Computer (radiometrically terrain-corrected gamma0, 10 m, UTM). Terrain correction matters on the NL coast. The proposal names GRD, and RTC is the same data with terrain correction applied. If RTC coverage or latency turns out to be poor in the M1 spike, fall back to `sentinel-1-grd` (open question Q3).
- Polarisations: VV and VH.
- **Orbit consistency:** within a tile, choose the relative orbit that has scenes in *both* windows, and the most scenes overall. If none exists, use all scenes and set `mixed_geometry=true`.
- Composite: per window, the median of linear gamma0, then converted to dB. The median reduces speckle. No other speckle filter in v1.
- Features: VV_pre, VH_pre, VV_post, VH_post (dB), plus the log ratios VV_post − VV_pre and VH_post − VH_pre (dB) = **6 channels**.

### 5.4 Indices

- `NDVI = (B08 − B04) / (B08 + B04)`
- `NBR = (B08 − B12) / (B08 + B12)`
- `dNBR = NBR_pre − NBR_post`

Use ε = 1e-6 in the denominators.

### 5.5 Data freshness

- Every result records the **newest acquisition date** used for each sensor (`s2_newest`, `s1_newest`). The UI shows it, e.g. "Optical: image from 14 Aug 2025".
- **Time to first estimate** for a fire = the first post-fire acquisition with ≥ 50% valid coverage of the area, for each sensor, minus the fire start date. It is measured for the Kingston fire and for NL test fires (§9.3).
- v1 uses Planetary Computer only. Copernicus Data Space may publish scenes earlier, but it needs an account and processing work, so it is a stretch goal (§2). The fetch step is an interface (`ImageSource`), so a new source plugs in without changing the pipeline.

## 6. Training data and labels

### 6.1 Sources

| Source | Use |
|--------|-----|
| Sentinel-2 L2A | Optical input. Also the source of severity labels (extended assessment). |
| Sentinel-1 RTC (or GRD) | Radar input |
| NBAC | Burned-area polygons, Canada. Defines the burned extent for labels. |
| CNFDB | Fire start dates, and cross-checks. End dates come from NBAC hotspots first (ADR 0016). |
| National Ecological Framework (AAFC) | Ecozone of each fire |
| ESA WorldCover 2021 | Land type context. Used to report severity by land type (ADR 0031), and as an optional input channel (see Q5). |
| OpenStreetMap, Microsoft Canadian Building Footprints | Exposure (§8). Not used in training. |

### 6.2 Fire selection

- NBAC fires from 2017–2024 (and 2025 once NBAC publishes it), area between 1 km² and 2,000 km². Large fires are chipped into tiles.
- Sampled across ecozones so the training set is not dominated by the Western boreal. Target: 200–400 fires.
- A fire is kept only if it has a clear pre composite, an initial post composite and an extended assessment composite (§6.3), each with ≥ 70% valid pixels. Smoky pixels are not valid.
- Fires with missing or doubtful dates, or with a post window outside summer, are dropped. The rules and the sampling are in ADR 0017, and the result for every candidate is in `config/fire_selection.csv`.

### 6.3 Label rules (avoid circular evaluation)  [ADR]

**The problem:** if severity labels are made by thresholding dNBR on the same images the model and baseline see, then the dNBR baseline *is* the labeller and gets a near-perfect score. The comparison would be meaningless.

**The rule:**

- **Model inputs** use the **initial assessment**: the pre window, plus a post window within 30 days of the fire end date. This matches the rapid use case.
- **Severity labels** use the **extended assessment**: dNBR between the pre composite and a composite from the **next growing season** (15 Jun–15 Sep, year Y+1). This is a standard practice and reflects lasting damage.
- Inside the NBAC polygon, extended dNBR thresholds (based on Key & Benson, with their moderate-low and moderate-high bins merged into one Moderate class). dNBR is unscaled (§5.4), not ×1000. Each bin includes its lower edge and excludes its upper edge, so dNBR = 0.27 is Moderate.

| Class | ID | Extended dNBR |
|-------|----|---------------|
| Unburned | 1 | dNBR < 0.10 |
| Low | 2 | 0.10 ≤ dNBR < 0.27 |
| Moderate | 3 | 0.27 ≤ dNBR < 0.66 |
| High | 4 | dNBR ≥ 0.66 |

- Rules are applied in this order:
  1. Water (WorldCover 80), no WorldCover data, nodata in any composite used, and ground that burned before the pre window (fires listed in ADR 0018): ignore (0). A smoke-suspect pixel with fewer than 3 views counts as nodata here (ADR 0018).
  2. Inside the NBAC polygon: the class from the table. Unburned islands inside the perimeter (dNBR < 0.10) are Unburned (1).
  3. In a 0–2 km ring outside the NBAC polygon: Unburned (1) if extended dNBR < 0.10, otherwise ignore (0), since it may be harvest or other disturbance.
  4. Everything else: ignore (0).
- A pixel is inside the polygon, or in the ring, when its centre is.
- Ignore pixels are left out of the loss and out of every metric.
- `LABEL_VERSION` in `terrascan/labels/severity.py` changes with any change to these rules.
- **Radar labels:** Unburned (1) = optical class 1. Burned (2) = optical classes 2–4. Ignore (0) otherwise.
- **Known limit:** NBAC is itself partly derived from satellite burn indices, so it is not fully independent ground truth. The evaluation report must say this. A hand-checked sample is in §9.

### 6.4 Splits  [ADR]

- **Test:** every fire whose centroid is in NL, including Kingston 2025. Never used for training, tuning or normalisation stats.
- **Validation:** 15% of the non-NL fires, chosen per fire (not per tile) and stratified by ecozone. A fire's ecozone is the ecozone of its centroid. In each ecozone, round(0.15 × n) fires go to validation, with a half rounded up, so an ecozone with few fires may get none. The M2 dataset report (T-2.7) lists fires per split per ecozone.
- **Train:** the rest.
- The fire IDs for each split, the random seed and the catalogue version are frozen in `config/splits.toml` at the end of M2.
- A fire's tiles all go to the same split, and any non-NL training or validation tile within 10 km of an NL fire is dropped (ADR 0019).
- A tile used by fires in two splits stays only in the first of test, validation, train (ADR 0019).
- Training and validation fires give at most 40 tiles each, NL test fires all their labelled tiles (ADR 0019).
- Normalisation statistics and any class weights are computed from training tiles only.

### 6.5 Versioning

- Chips and labels are tracked in DVC with an Azure Blob remote. A chip holds the composites and labels of one tile. `terrascan/pipeline/features.py` turns them into model channels, for training and for the worker alike (ADR 0019).
- `config/splits.toml`, `config/split_tiles.csv` and `config/normalisation.json` are in git.
- Each MLflow run logs the DVC hash, git SHA, config and metrics.

## 7. Models

### 7.1 Baseline 1: dNBR thresholds

- The initial-assessment dNBR with the §6.3 thresholds, applied to the initial-assessment images. It needs no training.

### 7.2 Baseline 2: Random Forest

- Per pixel, on the optical U-Net's input features (§7.3).
- Class-balanced sample, max 50k pixels per class. Settings in ADR 0020. The model is not saved.

### 7.3 Main model: optical U-Net

- `segmentation_models_pytorch.Unet`, `resnet34` encoder with ImageNet weights.
- **Input (25 channels):** 10 bands pre + 10 bands post + NDVI_pre, NDVI_post, NBR_pre, NBR_post, dNBR.
- **Output:** 5 logits (0 = ignore, 1–4 = severity).
- **Loss:** cross-entropy (`ignore_index=0`, class-weighted) + Dice.
- **Augmentations:** flips and 90° rotations, applied identically to pre and post. Small brightness jitter, applied identically to both.
- Trained on the developer's local GPU. Settings, sweeps and the input size are in ADR 0021.

### 7.4 Radar model: radar U-Net

- The same architecture. Input: the 6 channels from §5.3. Output: 3 logits (ignore, unburned, burned).
- **Radar baseline:** a threshold on the VH log ratio, tuned on validation for the best mean IoU of Unburned and Burned, trying both sides (ADR 0020). This is cheap and keeps the radar U-Net honest.

### 7.5 Best-available layer

Per pixel:

1. Optical severity (classes 1–4) if the post optical observation count ≥ 1 and the pixel isn't `smoke_suspect`.
2. Otherwise radar: Burned shows as **"Burned, severity unknown"** (class 5 in the product, not in training), and Unburned stays Unburned.
3. Otherwise nodata.

A source band records which sensor each pixel came from.

### 7.6 Export and serving

- ONNX (opset ≥ 17), with a fixed 320 × 320 input: the 256 × 256 tile plus a 32-pixel halo. Parity with PyTorch argmax must be ≥ 99.9% on 20 test tiles.
- Weights and ONNX files are loaded only after their sha256 matches the record (ADR 0021).
- Workers run ONNX Runtime on CPU.
- Versions look like `sev-r34-1.0.0` and `sar-r34-1.0.0`. Both are pinned in config and stored with every result.

### 7.7 Explainability

- Grad-CAM on the last decoder block, per tile and class, using the PyTorch model. It runs on demand in a separate `explain` service that includes CPU PyTorch.
- The API calls the service after the ownership check, with paths from our own records. The weights are checked against `model_versions.weights_sha256` before they are loaded (ADR 0027).

### 7.8 Fusion (stretch)

Not in v1. Since optical and radar are already co-registered on the same grid, fusion only needs a new model, not a new pipeline.

## 8. Exposure and recovery

### 8.1 Asset data  [ADR]

- **Buildings:** OSM building footprints for NL (Geofabrik extract). Microsoft Canadian Building Footprints for NL are also loaded. Where an OSM footprint and a Microsoft footprint overlap (> 50% of the smaller), only OSM is kept. The source is recorded per building.
  - Reason: OSM building coverage in rural NL is incomplete (proposal risk table), and Microsoft footprints fill gaps. Both are ODbL.
- **Roads:** OSM `highway=*` ways for NL, except `footway`, `path`, `steps`, `cycleway`, `corridor`, `proposed` and `construction` (ADR 0024).
- Loaded into PostGIS (`assets_buildings`, `assets_roads`), reprojected to EPSG:4326 for storage. Area and length are computed as geography.
- Each load records its source date. The UI and report show it.
- Jobs outside NL return `exposure: "not_available"` with a reason in v1. So do jobs without asset data, because an empty list would say that nothing was affected (ADR 0024).

### 8.2 Exposure step

Runs after the merge.

1. Polygonise the burned classes of the best-available layer into `severity_polygons(job_id, class, geom)` (4-connectivity, no smoothing, uncertain pixels included; ADR 0024).
2. **Buildings:** buffer each footprint by 10 m (one pixel). Its severity is the **maximum** class it touches, with Burned-unknown ranked between Low and Moderate. Max is conservative, which suits "likely affected".
3. **Roads:** intersect with the severity polygons and store km per class per road segment.
4. Store results in `affected_assets` (buildings: count by class; roads: km by class).
5. **Wording:** classes Moderate, High and Burned-unknown are reported as "likely affected". Low is reported as "possibly affected". Nothing is ever labelled destroyed.

### 8.3 Kingston check

- Count the buildings in Moderate + High (+ Burned-unknown) for the Kingston 2025 job, and compare with the official ~200 structures.
- Report the gap honestly, and break it down by source (OSM vs Microsoft). Note that "structures" in the official count may include sheds that are not in either dataset.

### 8.4 Recovery

- A **recovery job** takes a finished severity job and a list of years (fire year + 1 to today).
- Each tile and year becomes a task: a summer (15 Jun–15 Sep) Sentinel-2 composite, then mean NDVI and NBR per severity class, plus an **unburned control ring** (0.5–2 km outside the burned area, WorldCover forest only, outside all known fire perimeters; ADR 0024). It loads only the bands that these need.
- **Recovery index** per year and class = burned-class mean NBR / control mean NBR. 1.0 means back to the level of the surrounding forest. It is empty without at least 1 ha of clear control forest.
- Results go to `recovery(job_id, year, class, ndvi_mean, nbr_mean, control_nbr_mean, valid_fraction)`.
- One **map per summer** shows how green each burned pixel is, as a share of the control NBR, in four classes: under 0.3, 0.6, 0.9 and above (ADR 0033).
- Only same-season composites are compared, which the proposal requires.

## 9. Evaluation

### 9.1 Model accuracy

All test fires are in NL.

| Metric | Target |
|--------|--------|
| Optical U-Net mIoU (classes 1–4) | > both baselines (hard requirement) |
| Optical U-Net mIoU | ≥ 0.55 (initial; revisit after baselines) |
| Radar U-Net burned/unburned IoU | > radar threshold baseline |
| Per-class F1, confusion matrix | Reported |

Ignore pixels are left out. A labelled pixel without a prediction counts as a miss. Mean IoU averages the classes that occur (ADR 0020).

**CI model gate:** a fixed 50-tile regression set, drawn from validation fires and never from test fires. On `main`, CI scores the models of `config/models.toml` again. It fails if a score is not the registered one, or is more than 0.01 below the model that was registered before (ADR 0021, ADR 0046).

### 9.2 Label quality check

- Hand-check 300 random pixels across 3 NL test fires against a visual comparison of the high-resolution basemap and the extended composite.
- Report the label agreement rate.

### 9.3 Real-world checks

- **Kingston building count** (§8.3).
- **Time to first estimate** (§5.5): for the Kingston fire and every NL test fire, for both radar and optical. Reported as a table.

### 9.4 User validation

- Get feedback from at least one practitioner (provincial forestry, municipal emergency office or insurer) before the final version. Ask: would this map help, and what would it need?
- Write the notes up in `docs/reviews/user-feedback.md`.

## 10. Processing pipeline

### 10.1 Polygon validation

Reject with HTTP 422:

| Code | Rule |
|------|------|
| `invalid_geometry` | Not a valid Polygon or MultiPolygon |
| `too_large` | Area > 500 km² (geodesic) |
| `outside_region` | Not fully inside Canada (boundary + 5 km) |
| `too_many_vertices` | > 5,000 vertices |
| `bad_window` | Window rules (§5.1) violated |

### 10.2 Job types and lifecycle

- `job_type`: `severity` or `recovery`.
- Status: `queued -> running -> merging -> [exposure ->] succeeded | partial | failed`. The user can stop a job before it ends: `cancelled` (ADR 0032).
  - `partial`: some tiles are dead, and the rest are merged. The map marks the missing tiles.
  - `failed`: no tiles succeeded, or the merge failed. A failed exposure step does not fail the job (ADR 0024).

### 10.3 Queue and workers

One `job_tiles` row per task:

- severity: (job, tile)
- recovery: (job, tile, year)

Tile states: `pending -> claimed -> done | retry -> ... -> dead`, or `cancelled` with the job.

**Claiming (do not hold a transaction while processing):**

```sql
UPDATE job_tiles SET status='claimed', claimed_by=$worker, lease_until=now()+interval '3 min', attempts=attempts+1
WHERE id IN (
  SELECT id FROM job_tiles
  WHERE status IN ('pending','retry') AND next_attempt_at <= now()
  ORDER BY id
  LIMIT $n
  FOR UPDATE SKIP LOCKED)
RETURNING *;
```

- **Order:** task ids count up, so the oldest job is served first (ADR 0022).
- **Groups:** with the oldest task, a slot takes the open tasks of the same job and year in the same square of 4 × 4 tiles. They share their downloads. A task that failed before goes alone (ADR 0032).
- **Stopping:** workers look for stopped jobs every second and end their work. Finished tiles stay in the cache.
- **Lease reaper:** runs every 60 s in each worker. It renews the leases of its own tasks (3 minutes, ADR 0045), and resets expired `claimed` rows to `retry`, or to `dead` after 3 attempts.
- **Retry:** up to 3 attempts, with waits of 30 s and 2 min between them. After that, `dead` with the error stored.
- **Time limit:** each group runs in a process of its own, which is killed after 4 minutes without a sign of life (ADR 0023, ADR 0032).
- **Idempotent:** deterministic blob paths, then upsert.
- **Concurrency:** 4 groups at once in a worker, and 2 in Azure, where there is at most one worker with 4 GB (ADR 0041). A group needs about 2 GB of memory.
- **Sleeping:** in Azure the worker runs only while there is work. The API leaves a note in a storage queue after it has stored a job, and the worker removes the notes when no job is unfinished. If the API cannot leave a note, it stops the job and answers 503 (ADR 0041).
- **Merge trigger:** workers look for unfinished jobs without open tasks and claim them, with a lease of 10 minutes and up to 3 attempts (ADR 0023). This includes jobs whose tiles all came from the cache.

### 10.4 Caches  [ADR]

| Cache | Key | Content |
|-------|-----|---------|
| `composites` | (tile_id, sensor, window_start, window_end, orbit, pipeline_version) | S2: 10 bands + obs count + smoke mask. S1: 2 dB bands (VV, VH). |
| `tile_results` | (tile_id, pre window, post window, sensors, sev_model_version, sar_model_version, pipeline_version) | Severity, radar and best-available class COGs, plus max probability. True-colour COGs from before and after the fire (ADR 0027). |

- The composite cache lets jobs that share a pre window reuse it.
- `orbit` is the Sentinel-1 relative orbit, which depends on both windows of a job (§5.3). It is empty for Sentinel-2, and for Sentinel-1 when passes from all orbits were used (ADR 0022). The worker chooses the orbit before it looks in the composite cache.
- At job creation, tiles with a matching `tile_results` row are marked `done`, if that row was computed at least 5 days after the post window ended (ADR 0023). An optical row must have its photos too (ADR 0027), and every row its kind of land (ADR 0031).
- `pipeline_version` is a constant in `terrascan/pipeline/version.py`. Bump it whenever composite or preprocessing output changes.
- **Freshness caveat:** a post window that ends today can gain new scenes later. Composites are therefore cached only if `window_end <= today − 5 days`. Otherwise they are recomputed.

### 10.5 Merge

1. Mosaic the per-tile layers, clipped to the polygon: severity, radar, best-available and source. The photos from before and after the fire are not clipped (ADR 0027). The forest layer is the best-available one, only where WorldCover has trees (ADR 0031).
2. Mark pixels with max probability < 0.5 as **uncertain**. They are counted separately and excluded from the class totals.
3. `severity_stats(job_id, class, area_km2, uncertain_km2)`. Area = pixel count × 100 m² / 1e6. `land_stats` has the same per WorldCover class (ADR 0031).
4. Record `s1_newest` and `s2_newest`.
5. Then run the exposure step (§8.2) if the job is inside NL.

A recovery job has sums instead of layers. Its merge writes them to `recovery`, and draws the map of each summer (ADR 0033).

### 10.6 Blob layout

The same in a local folder and in Azure Blob Storage (ADR 0035).

```
composites/{tile_id}/s2/{start}_{end}/{pipeline_version}/composite.tif
composites/{tile_id}/s1/{start}_{end}/{orbit|mixed}/{pipeline_version}/composite.tif
tiles/{tile_id}/{cache_hash}/{severity|radar|best|source|before|after|land}.tif
tiles/{tile_id}/{cache_hash}/nbr.tif
jobs/{job_id}/{severity|radar|best|source|before|after|forest}.tif
jobs/{job_id}/recovery-{year}.tif
models/{model_version}/model.onnx | weights.pt | normalization.json | card.md | sha256.txt
```

All rasters are COGs (DEFLATE, 512 px internal tiles, with overviews).

### 10.7 Performance note

Each severity tile now needs 2 S2 composites and 2 S1 composites. A 100 km² job is about 20 tiles. With 8 parallel slots, each tile must finish in under ~2 min to meet the 5-minute target. The M1 spike measures this, and gate G1 decides it.

Neighbouring tiles share their downloads since ADR 0032. On a laptop with 4 slots, a fire of 67 tiles (310 km²) took 2 min 40 s instead of 12 min 38 s, and three summers of its recovery 3 min 30 s instead of 22 min 28 s.

## 11. Data model

Geometry is EPSG:4326 for storage, with a GiST index on every geometry column. Times are `timestamptz`.

| Table | Key columns |
|-------|-------------|
| `users` | id (uuid), entra_oid, created_at |
| `user_details` | user_id, birthday, phone, picture, city, state, country. All optional (ADR 0037) |
| `removed_jobs` | job_id, created_at, files_removed. Jobs of deleted accounts, for a day or until their files are gone (ADR 0043) |
| `areas` | id, user_id, name, geom |
| `fires` | id, source (nbac/cnfdb), source_id, source_version, cnfdb_id, name, year, start_date, start_source, end_date, end_source, dates_disagree, area_ha, prescribed, ecozone, geom (point for CNFDB-only fires) (ADR 0016) |
| `jobs` | id, user_id, area_id, job_type, parent_job_id, geom, epsg, fire_start, pre_start/end, post_start/end, sensors, season_mismatch, status, sev_model_version, sar_model_version, pipeline_version, s1_newest, s2_newest, error, merge_attempts, merge_lease_until, traceparent, created_at, finished_at (ADR 0023) |
| `job_tiles` | id, job_id, tile_id, year (nullable), status, attempts, claimed_by, lease_until, next_attempt_at, last_error, stats (recovery sums, ADR 0024) |
| `composites` | id, cache key (§10.4), path, obs_count_mean, mixed_geometry, newest (ADR 0022) |
| `tile_results` | id, cache key (§10.4), paths, pre_fallback, mixed_geometry, s1_newest, s2_newest, computed_at (ADR 0022, ADR 0023) |
| `results` | job_id, severity_path, radar_path, best_path, source_path, before_path, after_path, forest_path, exposure, osm_date, msft_date (ADR 0024, ADR 0027, ADR 0031) |
| `severity_stats` | job_id, class, area_km2, uncertain_km2 |
| `land_stats` | job_id, land (WorldCover class), class, area_km2, uncertain_km2 (ADR 0031) |
| `severity_polygons` | job_id, class, geom |
| `assets_buildings` | id, source (osm/msft), source_id, source_date, geom |
| `assets_roads` | id, osm_id, highway, source_date, geom |
| `affected_assets` | job_id, asset_type, asset_id, class, source, length_km (roads), geom |
| `recovery` | job_id, year, class, ndvi_mean, nbr_mean, control_nbr_mean, valid_fraction |
| `recovery_maps` | job_id, year, path (ADR 0033) |
| `model_versions` | id (the version name), kind (sev/sar), mlflow_run_id, dvc_data_hash, mean_iou, per_class_iou, sha256, weights_sha256, active |

Migrations use Alembic.

## 12. API

FastAPI, under `/api/v1`, with OpenAPI generated from code.

**Error shape:** `{"error": {"code": "...", "message": "...", "details": {...}}}`.

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health`, `/ready` | Liveness and DB check |
| GET | `/fires?bbox=&year=` | Known fires to pick from, with rough outlines for the map view (ADR 0026) |
| GET | `/fires/{id}` | One fire, with an outline that a job accepts |
| POST | `/areas`, GET `/areas` | Save and list areas |
| GET | `/profile` | The optional details of the user who asks: birthday, phone number, picture, city, state and country (ADR 0037) |
| POST | `/profile`, `/profile/picture` | Change or remove them |
| POST | `/account/delete` | Delete the user who asks, with everything that belongs to them. Returns 204 (ADR 0043). |
| POST | `/windows/suggest` | Default windows and season info for an area and fire start date. Checks the user's own windows instead when they are given. |
| POST | `/jobs` | Start a severity job. Returns 202, or 200 if fully cached. |
| GET | `/jobs` | The user's own severity jobs, the newest 100: status, rough outline, burned area, and the known fire with the same area |
| GET | `/jobs/{id}` | Status, task counts, timings, newest image dates |
| GET | `/jobs/{id}/events` | SSE progress |
| POST | `/jobs/{id}/cancel` | Stop a job. It has no effect on a finished one (ADR 0032). |
| GET | `/jobs/{id}/severity` | Area per severity class, also for each kind of land |
| GET | `/jobs/{id}/assets` | Likely affected buildings and roads (counts, km, GeoJSON) |
| POST | `/jobs/{id}/recovery` | Start a recovery job for this fire |
| GET | `/jobs/{id}/recovery` | Recovery time series, and the map of each summer |
| GET | `/jobs/{id}/recovery/{year}/tiles/{z}/{x}/{y}` | Map tiles of one summer. The id is that of the recovery job. |
| GET | `/jobs/{id}/layers` | Layer list with legends and tile URL templates: best available, forest only, severity, radar, source, and the photos before and after |
| GET | `/jobs/{id}/layers/{layer}/tiles/{z}/{x}/{y}` | Map tiles. Ownership is checked, then the API draws the tile (ADR 0038). |
| POST | `/jobs/{id}/explain` | Grad-CAM for `{tile_id, class_id}`, as a PNG data URL with its corners |

**Changes from the proposal:**

- `/tiles/{z}/{x}/{y}` becomes the owner-checked job layer route (security, §15.4).
- `/areas/{id}/recovery` becomes `/jobs/{id}/recovery`, because recovery needs a specific fire's burn mask.

Every owned resource returns 404 to a non-owner.

**Limits (configurable):**

- Per user: 10 jobs in 24 hours, 2 running at once, 60 requests/min. Map tiles have their own limit of 1,200/min (ADR 0023). One explanation at a time (429 `one_at_a_time`).
- Global: 20 jobs in 24 hours (ADR 0034). Over the limit returns 429 `daily_limit`.
- The database stops an API query after 10 seconds. The answer is 503 `too_slow` (ADR 0026).

## 13. Non-functional requirements

| Requirement | Target | Check |
|-------------|--------|-------|
| Max area | 500 km² | Tests |
| 100 km² job, cold cache | < 5 min p50 | Locust + timings (risk: §10.7) |
| Repeat request | < 2 s, while the worker is awake (ADR 0041) | Locust |
| Concurrent jobs | ≥ 10 queued without loss | Locust |
| Map layers | First tiles < 2 s | Playwright |
| No job lost | Every task ends `done` or `dead` | Integration test with killed workers |
| Reproducibility | Result → model version → MLflow run → DVC hash | Audit 3 results |
| Availability | Best effort, one region | — |

## 14. Observability

- OpenTelemetry traces each job from the API through the queue, worker, merge and exposure steps.
- Structured JSON logs with `job_id` on every line.
- Metrics: queue length, time per tile (per sensor), failure rate, cache hit rate, job duration, and newest-image age.

## 15. Security  [ADR]

Security is a v1 requirement. A rule here may only be relaxed with an ADR.

### 15.1 Assets and threats

| Asset | Main threats |
|-------|--------------|
| Azure subscription and budget | Cost abuse (job spam), leaked credentials, over-privileged CI identity |
| User accounts, areas, jobs | Reading another user's data (IDOR), token theft |
| **Likely-affected building locations** | Misuse during an evacuation (e.g. targeting empty homes), and over-reading of "likely" as "destroyed" |
| Database | SQL injection, public exposure, over-privileged roles |
| Blob storage | Public containers, leaked SAS, model tampering |
| Secrets | Committed to git, printed in logs |
| Supply chain | Vulnerable dependencies, unpinned Actions, unsafe pickles |

### 15.2 Authentication and authorization

- Everything except `/health`, `/ready`, the credits page and the privacy policy requires an Entra External ID JWT. Check the signature (JWKS), `iss`, `aud`, `exp` and `nbf`.
- Load every owned resource by `(id, user_id)`. Return 404 if it isn't the caller's. IDs are UUIDv4.
- The IDOR test suite covers every owned route.
- `AUTH_DISABLED=true` is allowed only when `ENV=local`. Otherwise the app refuses to start.
- The web app uses the authorisation code flow with PKCE and no client secret. Tokens are only in the session storage of the tab (ADR 0034).
- Names and email addresses are kept only at Microsoft. The profile page reads and changes them there. Our API and database never get them (ADR 0036).
- A user may add a birthday, a phone number, a picture, and a city, state and country. They are in our database, and only the user gets them (ADR 0037). They are never in a log.
- A user can delete their account. That deletes their data in our database at once and their files soon after. The owner deletes the sign-in at Microsoft within 30 days (ADR 0043).
- The privacy policy at `/privacy` is open to everybody and has no script. A change of what is kept, sent or deleted also changes the policy and its date (ADR 0044).

### 15.3 API and input handling

- Body ≤ 1 MB, ≤ 5,000 vertices. Strict Pydantic models. PostGIS validation uses bound parameters.
- SQLAlchemy bound parameters only. Never format SQL strings.
- CORS allows only the Static Web App origin (plus localhost in local env).
- SSE uses a fetch-based client with the `Authorization` header. Tokens never go in URLs.
- Rate and daily limits are enforced before any compute.
- Errors never include stack traces, SQL or paths.
- Static Web App headers: CSP, HSTS, `X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors 'none'`. They are in `frontend/staticwebapp.config.json`. Unknown addresses show a page of ours, because the one of Azure has none of these headers. The API sends HSTS and `Cross-Origin-Resource-Policy` too.

### 15.4 Map tiles and storage

- The API draws the map tiles (ADR 0038). It maps `(job_id, layer)` to a fixed path of our storage after the ownership check, and opens the file only as a GeoTIFF. A user-supplied URL or path never reaches rasterio or GDAL.
- Managed identity for Blob. No account keys. All containers are private. Our token is only sent to an address of Azure Blob Storage (ADR 0035).
- Direct downloads, if ever needed: a user-delegation SAS, read-only, one blob, ≤ 15 min.
- Model files are verified against the `model_versions.sha256` before loading. Use `torch.load(weights_only=True)`. Pickle or joblib files are loaded only from our own Blob after the hash check.

### 15.5 Sensitive outputs

- Asset results are only visible to the job owner. There is no public or anonymous view of likely-affected buildings.
- For buildings and roads, no addresses, owner names or other personal data are stored or shown. Only footprints, the source and the severity class.
- Every damage view and export carries the disclaimer: "Likely affected, from 10 m satellite data. Not a damage assessment."
- API field names and UI copy never use "destroyed" or "damaged" for a single building. A test checks the UI strings and API schema for those words.

### 15.6 Secrets and identity

- No secrets in git. `.env` is gitignored and `.env.example` holds names only.
- `gitleaks` runs as a pre-commit hook and in CI. GitHub secret scanning and push protection are on.
- Managed identity for Blob, PostgreSQL and the wake-up queue. Any remaining secrets are stored as Container Apps secrets.
- After the CI has passed on `main`, GitHub deploys to Azure through OIDC, scoped to the TerraScan resource group. The identity can only change the container apps and upload the website. Changes of the database and models are deployed by hand (ADR 0042).
- The settings of Azure that matter for security are listed in `docs/cloud.md`, with a way to check each (ADR 0035).
- Logs never contain tokens, SAS URLs or `Authorization` headers.
- If Copernicus Data Space is added later (stretch), its credentials are a Container Apps secret, read only by the worker.

### 15.7 Database

- A public address with a firewall that lets in only our container apps, and the developer while they work on it (ADR 0039). Only Microsoft Entra logins, no passwords. TLS is required. In Azure the apps log in with a token of their managed identity, and check the certificate of the server (ADR 0035).
- Roles:
  - `terrascan_migrate`: owns the tables and runs the migrations.
  - `terrascan_api`: reads all tables. Inserts and updates users, user details, areas, jobs and job tiles only. Deletes only users, and lists the jobs of deleted accounts (ADR 0043).
  - `terrascan_worker`: reads jobs, fires, assets and model versions. Writes job progress, the queue, cache and results tables. No access to users, user details or areas.
- The roles cannot log in. Logins are members of one role (ADR 0022).
- No app connects as admin.

### 15.8 Supply chain and build

- Lock files are committed. Dependabot is on for pip, npm, Actions and Docker.
- CI runs `pip-audit`, `npm audit --audit-level=high` and Trivy. High or critical findings fail the build unless waived in `docs/security/waivers.md` with an expiry date. In the images, only findings with a fixed version count (ADR 0040).
- Actions are pinned to a commit SHA, with minimal `permissions:`.
- Images are built in CI and pushed to GHCR, where they are public (ADR 0040). They use slim bases, have no `pip`, run as non-root and have a read-only root filesystem where possible.

### 15.9 Not exposed

- MLflow and the explain service have no public ingress. The database is behind a firewall (§15.7). The explain service has no sign-in, so only the API may reach it.
- OpenAPI `/docs` is public only in local env.

### 15.10 Acceptance

- IDOR suite passes.
- The startup guard works.
- CI security scans are green.
- The checks in `docs/cloud.md` pass: no anonymous access to Blob, no database open to other addresses, and no public explain service.
- A ZAP baseline scan has no high findings.
- The wording test passes.

## 16. Open questions

| # | Question | Default if not answered |
|---|----------|-------------------------|
| Q1 | Final deadline and course checkpoints? | ~16 weeks from 2026-12-14 |
| Q2 | Is NBAC 2025 (with Kingston) published? | **Answered (T-1.1): yes**, record `2025_684` in the 2026-05-13 release. The record also covers the May 2025 Adam's Cove fire, so take the Kingston start date (3 Aug 2025) from elsewhere. |
| Q3 | Does `sentinel-1-rtc` cover NL with acceptable latency? | **Answered (T-1.5): yes**, so no GRD fallback. Every GRD pass over Kingston is also in RTC. One NL pass was listed within 10.3 h of acquisition (a single check). VV/VH covers the whole Kingston fire only every 12 days, because descending passes carry HH/HV. See the [M1 review](reviews/M1.md). |
| Q4 | Are the smoke thresholds (§5.2) right? | **Answered (T-1.4): no.** Replaced by B02 > 0.10 per scene (ADR 0015). Check it on training fires in M2. |
| Q5 | Add WorldCover as an input channel? | No in v1. Try it as an ablation if time allows. |
| Q6 | Which practitioner to contact, and when? | Send requests in M5 and collect feedback by M8 |
| Q7 | Licences: is ODbL attribution for OSM and Microsoft footprints shown correctly? | Credits page lists all sources and their licences |
