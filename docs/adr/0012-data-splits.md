# ADR 0012: Train, validation and test splits

- Status: Accepted. The details are in [ADR 0019](0019-training-chips.md), which also applies the 10 km buffer to validation tiles.
- Date: 2026-12-19
- Spec: §6.4 (splits), §6.2 (fire selection), §9.1 (CI model gate)
- Builds on: [ADR 0005](0005-nl-fires-held-out-for-testing.md) (NL fires are test-only)

## Context

ADR 0005 fixes the test set: every NL fire, and nothing else. This ADR decides how the remaining fires are split into train and validation, and what the splits control.

Facts:

- The target is 200 to 400 selected fires across Canada (§6.2). Each fire gives from one tile to many hundreds of tiles.
- Validation is used for early stopping, the hyperparameter sweep (max 10 runs), threshold tuning for the radar baseline, and the 50-tile CI regression set (§9.1).
- Burn severity looks different by ecozone (forest type, terrain, climate). Most Canadian burned area is in the western boreal, so a random choice of fires would give a validation set that is mostly western boreal.
- Tiles from one fire are strongly correlated, and so are nearby fires from the same season.
- Results must be reproducible. Anyone must get the same split from the same catalogue.

## Decision

- **Test:** as in ADR 0005. Every fire whose centroid is in NL.
- **Validation:** 15% of the non-NL fires, chosen **per fire** and **stratified by ecozone**. Each fire's ecozone is the ecozone of its centroid. In each ecozone, round(0.15 × n) fires go to validation.
- **Train:** all other non-NL fires.
- **Whole fires only:** all tiles of a fire are in the same split.
- **Buffer:** any non-NL training tile within 10 km of an NL fire is dropped (ADR 0005).
- **Frozen:** the fire IDs of each split, the random seed and the catalogue version are written to `config/splits.toml` at the end of M2. After that the file only changes through a new ADR.
- **Train-only statistics:** normalisation statistics (per-channel mean and standard deviation) and any class weights are computed from training tiles only.
- **Checked by a test:** no fire ID and no tile ID appears in two splits, and no NL fire is in train or validation.

## Alternatives considered

- **Random tile split:** the common default. Rejected: tiles from the same fire land in train and validation, so validation scores are inflated and early stopping and tuning are misled.
- **Random fire split without strata:** simpler. Rejected: rare ecozones can end up with no validation fires, and validation would mostly measure the western boreal.
- **Spatial blocks (for example 100 km cells) instead of fires:** handles fires that touch each other. Rejected for v1: more complex, and the per-fire split with the NL test set already blocks the main leak. It can be added if neighbouring fires turn out to be a problem.
- **k-fold cross-validation over fires:** better use of the data. Rejected: k times the training cost on free GPUs.
- **Split by year (train on older fires, validate on recent):** tests change over time. Rejected for v1: the years are unevenly distributed, and the main question is generalising to a new region, not a new year.

## Consequences

- Validation scores are a fair guide for tuning, though they are not a substitute for the NL test score.
- Two non-NL fires next to each other in the same season can still be in different splits. This mild leak only affects validation, never the NL test set.
- Ecozones with very few fires may get no validation fire after rounding. The M2 dataset report (T-2.7) lists fires per split per ecozone so this is visible.
- Normalisation statistics must be recomputed whenever the training split changes, and they are versioned with the model.
- The CI regression set is drawn from validation fires only.
- Revisit if the M2 dataset report shows a split badly unbalanced by class or ecozone, or if neighbouring fires turn out to leak.
