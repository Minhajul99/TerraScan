# ADR 0019: Training chips, split details and statistics

- Status: Proposed
- Date: 2026-12-21
- Spec: §6.4 (splits), §6.5 (versioning), §7.3 and §7.4 (model inputs)
- Builds on: [ADR 0010](0010-tile-grid-and-crs.md), [ADR 0012](0012-data-splits.md), [ADR 0017](0017-fire-selection.md), [ADR 0018](0018-label-details.md)

## Context

The selection (ADR 0017) gives 373 fires. Their perimeters and 2 km rings cover 10,938 tiles of the frozen grid: a median of 16 per fire, and up to 376. Measured on three fires, one tile takes about 22 s to make through the image API, and a chip is about 2.2 MB. The spec does not say:

- which tiles of a fire become chips, or how many;
- what a chip holds and in which format;
- what happens to a tile used by two fires in different splits, and whether the 10 km NL buffer also covers validation;
- how class weights are computed, and how round(0.15 × n) rounds a half.

## Decision

**Tiles**

- A fire's tiles are those of the frozen grid that overlap its perimeter buffered by 2 km.
- Each tile is looked at in a fixed random order: the sha256 of a seed, the fire ID and the tile ID.
- A training or validation fire keeps at most **40 tiles**, and only tiles where at least **5%** of the pixels have a label. NL test fires keep every tile with at least one labelled pixel, so they are evaluated whole.
- Chips are 256 × 256 pixels, the tile without a halo.

**Contents.** One compressed `.npz` per tile in `data/chips/labels-v{LABEL_VERSION}/{fire}/`, holding composites, not model channels:

| Array | Type | Content |
|---|---|---|
| `s2_pre`, `s2_post` | uint16 (10, 256, 256) | Composite bands, reflectance / 1e-4 |
| `s2_pre_views`, `s2_post_views` | uint8 | Clear views per pixel, capped at 255. 0 = no data |
| `s2_pre_smoke`, `s2_post_smoke` | bool | `smoke_suspect` |
| `s1_pre_db`, `s1_post_db` | float16 (2, 256, 256) | VV and VH in dB. NaN = no data |
| `label_optical`, `label_radar` | uint8 | Labels (ADR 0011, ADR 0018) |

- `terrascan/pipeline/features.py` turns the composites into the 25 optical and 6 radar channels. Training and the worker use the same functions.
- Chips are read with `allow_pickle=False`.
- A `.json` summary sits next to each tile, including tiles that were not kept. It records the windows, class counts, radar orbit, `mixed_geometry`, newest image dates and versions. A tile with a summary is not made again.

**Splits** (adds to ADR 0012)

- round(0.15 × n) rounds a half up, so n = 10 gives 2 validation fires and n = 30 gives 5.
- A tile used by fires in two splits stays only in the first of test, validation, train. Two fires in the same split may share a tile.
- The 10 km buffer around NL fires applies to validation tiles as well as training tiles. Distances are measured in EPSG:3978 (Canada Atlas Lambert), because fires lie in different UTM zones.
- A fire left without tiles is removed from the split lists.
- Every chip and its split is written to `config/split_tiles.csv`, next to `config/splits.toml`.

**Statistics** (`config/normalisation.json`)

- Per-channel mean and standard deviation over every finite pixel of the training tiles.
- Class weights by median frequency balancing: the weight of a class is the median class frequency divided by its own. Ignore gets 0.
- The file records the sha256 of `config/split_tiles.csv`, so a model can check that its statistics belong to the split.

## Alternatives considered

- **Every tile of every fire:** about 10,900 tiles, about 5 hours more, and the largest fires would dominate training. Rejected.
- **Store the 25 and 6 model channels:** ready to train. Rejected: about 40% larger, less exact for the bands, and the channel code would exist twice.
- **GeoTIFF per tile:** opens in GIS tools. Rejected: slower to read in training, and the tile ID already gives the place.
- **Inverse-frequency class weights:** simple. Rejected: the rarest class gets very large weights, which makes training unstable.

## Consequences

- About 6,500 chips and 14 GB. They are tracked with DVC, never git.
- DVC tracks `data/chips` and `data/models` as two folders (`data/chips.dvc`, `data/models.dvc`). The cache uses hardlinks, so the data is not stored twice on disk. DVC makes the tracked files read-only to protect the cache: run `dvc unprotect` on a folder before writing into it again, then `dvc add` it. The Azure Blob remote comes later (T-2.6). Until then the only copy is on the training PC.
- Training fires count equally up to 40 tiles. A big fire still gives more tiles than a small one, but at most 40.
- Labrador fires have only HH/HV radar passes, so many NL test tiles have no radar input. The dataset report counts this.
- Changing the cap, the share or the seed changes the dataset, so it needs a new ADR and new chips.
