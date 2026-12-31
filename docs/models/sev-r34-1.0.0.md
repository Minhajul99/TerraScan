# Model card: sev-r34-1.0.0 (optical burn severity)

The optical U-Net that maps burn severity from Sentinel-2 (spec §7.3, T-4.7).

TerraScan is a decision-support prototype. This model does not replace an official damage or severity assessment.

## Summary

| | |
|---|---|
| Version | `sev-r34-1.0.0` |
| Task | Per-pixel severity: Unburned, Low, Moderate, High (Ignore is left out) |
| Architecture | `segmentation_models_pytorch.Unet`, `resnet34` encoder, ImageNet weights |
| Input | 25 channels at 10 m: 10 Sentinel-2 bands pre and post, NDVI and NBR pre and post, dNBR |
| Tile | Trained on 256 × 256 px. Served as 320 × 320 px: the tile plus a 32 px mirrored halo |
| File | `data/models/onnx/sev-r34-1.0.0.onnx`, opset 17 |
| ONNX sha256 | `8f7d1babb4dd2c35e17726eb9de70d4e7910124a18a9b2ab5057d1bde6fe376b` |
| PyTorch weights sha256 | `c802d0076e32ec002a8ee96d9a025830f2d4f54278aff972bd30c9a3e6da9adb` |
| MLflow run | `120f6f0998b5448caa2fb57a6df1230e` (experiment `optical-unet`) |
| Pipeline / label version | 0.1.0 / 1 |

## Data

- **Labels:** extended dNBR classes inside the NBAC perimeter, from the next growing season, plus an unburned ring around each fire (spec §6, ADR 0018). Model inputs come from the initial post-fire window, never from the images used for the label (CLAUDE.md invariant 2).
- **Fires:** 280 training fires (4,960 tiles) and 50 validation fires (844 tiles) across Canada, sampled for balance across ecozones. 43 NL fires (970 tiles) are test only (ADR 0012, ADR 0019). They were never used for training, tuning or normalisation stats. Splits are by fire, never by tile. See [the M2 dataset report](../reviews/M2-dataset.md).
- **Class balance (training labelled pixels):** Unburned 73.6%, Low 4.7%, Moderate 14.6%, High 7.2%.
- **Normalisation:** per-channel mean and std from the training tiles only (`config/normalisation.json`).
- **Seasons:** post images are from summer only (ADR 0017).

## Training

- Loss: class-weighted cross-entropy + 2.0 × Dice. Ignore pixels are left out.
- AdamW, learning rate 3e-4, weight decay 1e-4, OneCycle schedule (10% warm-up), batch 16, bf16 on an RTX 5070 Ti Laptop GPU (ADR 0021).
- 30 epochs at most, early stop after 8 epochs without a better validation mIoU. The best epoch was 24.
- Augmentation: random 90° rotations, flips, and one brightness factor (±5%) for every reflectance band, pre and post together. The factor leaves NDVI, NBR and dNBR unchanged.
- Chosen from a sweep of 10 runs, each changing one setting from the defaults. The best validation mIoU was 0.6206 (Dice weight 2.0). Every run except Dice weight 0 landed within 0.002 of it. A different seed alone moved the score by as much, so the choice among those runs is close to noise.
- Code: commit `1848a4e`. The run is tagged `043924a` with uncommitted changes. Those changes were the epoch sampler fix and the split files, committed in `1848a4e` and the four commits before it.

## Results

Test = the 43 NL fires. Mean IoU averages the four classes. A labelled pixel without a prediction (an input missing) counts as a miss (ADR 0020).

| Model | Test mIoU | Validation mIoU | Kingston (`2025_684`) mIoU |
|---|---|---|---|
| **sev-r34-1.0.0** | **0.567** | **0.620** | 0.421 |
| Random Forest on the 25 features | 0.558 | 0.535 | **0.552** |
| Initial dNBR thresholds | 0.483 | 0.448 | 0.479 |

Gate G3 (beat both baselines on the test fires) passes. The spec target of mIoU ≥ 0.55 is met. The margin over the Random Forest is small (0.009).

Per class, test fires:

| Class | IoU | F1 | dNBR IoU | Random Forest IoU |
|---|---|---|---|---|
| Unburned | 0.946 | 0.972 | 0.917 | 0.925 |
| Low | 0.297 | 0.458 | 0.168 | 0.274 |
| Moderate | 0.524 | 0.688 | 0.376 | 0.481 |
| High | 0.502 | 0.668 | 0.472 | 0.550 |

Confusion matrix, test fires, in pixels (rows: label, columns: prediction):

| Label \ Prediction | None | Unburned | Low | Moderate | High |
|---|---|---|---|---|---|
| Unburned | 220,115 | 22,260,104 | 866,257 | 97,221 | 1,670 |
| Low | 7,507 | 56,732 | 985,150 | 287,767 | 21,691 |
| Moderate | 43,090 | 18,500 | 869,871 | 3,074,941 | 873,304 |
| High | 13,246 | 1,831 | 225,217 | 599,764 | 1,749,546 |

The model beats the dNBR baseline on 35 of the 43 test fires.

- Regression set (50 validation tiles, `config/regression_tiles.csv`): mIoU 0.5886, registered in `config/models.toml`.
- ONNX parity with PyTorch: 100.000% of pixels agree on 20 test tiles (needs ≥ 99.9%).

## Known limits

- **Kingston is worse than both baselines.** On the Kingston fire the model scores 0.421, against 0.479 for dNBR thresholds and 0.552 for the Random Forest. Most of the gap is in High (IoU 0.367 against 0.589): the model calls much of the High area Moderate. Across all test fires, 23% of High pixels are predicted Moderate. Kingston results should be read with this in mind, and the M4 review should look into the cause.
- **Low is the weakest class** (IoU 0.297). Low and Moderate are often swapped. Low is also the rarest class in training (4.7% of pixels).
- **NBAC is not independent ground truth.** NBAC perimeters are partly mapped from satellite burn indices, and the labels themselves are dNBR classes. Agreement with the labels is not proof of agreement with conditions on the ground (spec §6.3). The hand check of 300 label pixels (spec §9.2, T-3.6) has not been scored yet. Its agreement rate goes here once it is.
- **Test fires come from two ecozones only.** The NL test fires are in the Boreal Shield (14) and the Taiga Shield (29). The test scores say little about other ecozones.
- **Summer only.** The model was trained on summer post images (ADR 0017). Results for fires that end in late September or later are outside what it was trained on.
- **Smoke and cloud.** The model has no smoke input. Pixels flagged `smoke_suspect`, or without a clear post observation, fall back to the radar model in the product (spec §7.5). A pixel missing any input gets no prediction.
- **Validation was used for model choice.** The validation scores are optimistic. Use the test scores.

## Use

- Intended use: a first severity map after a fire in Canada, to help decide where to look first.
- Not for: official damage counts, insurance decisions on single properties, or anything that needs ground truth.
- Load only through `terrascan.ml.onnx_model.OnnxModel`, which checks the sha256 before it creates the session.
