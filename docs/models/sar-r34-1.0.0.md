# Model card: sar-r34-1.0.0 (radar burned area)

The radar U-Net that maps an early burned area from Sentinel-1 (spec §7.4, T-4.7).

TerraScan is a decision-support prototype. This model does not replace an official damage or severity assessment.

## Summary

| | |
|---|---|
| Version | `sar-r34-1.0.0` |
| Task | Per-pixel Unburned or Burned (Ignore is left out). Severity is not predicted |
| Architecture | `segmentation_models_pytorch.Unet`, `resnet34` encoder, ImageNet weights |
| Input | 6 channels at 10 m: Sentinel-1 RTC VV and VH in dB, pre and post, and the VV and VH log ratios |
| Tile | Trained on 256 × 256 px. Served as 320 × 320 px: the tile plus a 32 px mirrored halo |
| File | `data/models/onnx/sar-r34-1.0.0.onnx`, opset 17 |
| ONNX sha256 | `5252e9a66cf79e6cd97b54d047938330f5d5312f63600d47b4fd16565f95049d` |
| PyTorch weights sha256 | `01cfc59561dcbc1981f69afeba517f695b5112d0ccad6843cd0f0f68b1abe04a` |
| MLflow run | `c1db29b20e9e4f4c80d305c0e6843872` (experiment `radar-unet`) |
| Pipeline / label version | 0.1.0 / 1 |

## Data

- **Labels:** the optical labels collapsed to two classes. Low, Moderate and High become Burned (spec §6). The labels come from the next growing season. Model inputs come from the initial post-fire window.
- **Fires:** the same split as the optical model: 280 training fires (4,960 tiles), 50 validation fires (844 tiles) and 43 NL test fires (970 tiles), split by fire. NL fires were never used for training, tuning or normalisation stats. See [the M2 dataset report](../reviews/M2-dataset.md).
- **Radar coverage:** 83.4% of training tiles and 77.9% of test tiles have radar. 19.8% of training tiles and 28.5% of test tiles mix pre and post orbits (`mixed_geometry`, CLAUDE.md invariant 5).
- **Class balance (training labelled pixels):** Unburned 73.6%, Burned 26.4%.
- **Normalisation:** per-channel mean and std from the training tiles only (`config/normalisation.json`).

## Training

- Loss: class-weighted cross-entropy + 1.0 × Dice. Ignore pixels are left out.
- AdamW, learning rate 3e-4, weight decay 1e-4, OneCycle schedule (10% warm-up), batch 16, bf16 on an RTX 5070 Ti Laptop GPU (ADR 0021).
- 30 epochs at most, early stop after 8 epochs without a better validation mIoU. The best epoch was 24.
- Augmentation: random 90° rotations, flips, and one shift (±0.5 dB) for the four dB channels, pre and post together. The shift leaves the log ratios unchanged.
- Chosen from a sweep of 4 runs. The defaults scored best on validation (0.7694, on pixels with a prediction during training). Learning rate 1e-4 scored 0.7625, 1e-3 scored 0.7412 and Dice weight 0 scored 0.7367.
- Code: as for `sev-r34-1.0.0`, commit `1848a4e`.

## Results

Test = the 43 NL fires. Mean IoU averages Unburned and Burned. A labelled pixel without a prediction (no radar pair) counts as a miss (ADR 0020).

| Model | Test mIoU | Validation mIoU | Kingston (`2025_684`) mIoU |
|---|---|---|---|
| **sar-r34-1.0.0** | **0.547** | **0.665** | **0.809** |
| VH log-ratio threshold (−2.55 dB) | 0.310 | 0.395 | 0.259 |

Gate G4 (beat the radar threshold on the test fires) passes.

| Class | Test IoU | Test F1 | Threshold IoU |
|---|---|---|---|
| Unburned | 0.628 | 0.772 | 0.524 |
| Burned | 0.465 | 0.635 | 0.096 |

27.5% of the labelled test pixels have no radar pair, so they get no prediction and count as misses. On the pixels that have a prediction, the test IoU is 0.844 for Unburned and 0.615 for Burned (mean 0.729).

Confusion matrix, test fires, in pixels (rows: label, columns: prediction):

| Label \ Prediction | None | Unburned | Burned |
|---|---|---|---|
| Unburned | 6,434,973 | 15,814,447 | 1,195,947 |
| Burned | 2,435,737 | 1,728,490 | 4,663,930 |

- Regression set (50 validation tiles, `config/regression_tiles.csv`): mIoU 0.6683, registered in `config/models.toml`.
- ONNX parity with PyTorch: 100.000% of pixels agree on 20 test tiles (needs ≥ 99.9%).

## Known limits

- **Gaps in radar coverage.** Over NL, VV/VH covers a whole fire only every 12 days, because the descending passes carry HH/HV ([M1 review](../reviews/M1.md)). About a quarter of the labelled test pixels had no usable pair. Those areas have no radar result.
- **Burned or unburned only.** The product shows radar Burned as "Burned, severity unknown" (spec §7.5).
- **Mixed geometry.** Pre and post from different orbits change the backscatter for reasons other than fire. 28.5% of test tiles are mixed, more than in training (19.8%).
- **NBAC is not independent ground truth.** As for the optical model, the labels come from NBAC perimeters and dNBR classes. The hand check (spec §9.2, T-3.6) has not been scored yet.
- **Test fires come from two ecozones only** (Boreal Shield and Taiga Shield).
- **Validation was used for model choice.** Use the test scores.

## Use

- Intended use: an early burned-area map when clouds or smoke block Sentinel-2, and the fallback where the optical model has no clear post observation.
- Not for: severity, official damage counts, or decisions on single properties.
- Load only through `terrascan.ml.onnx_model.OnnxModel`, which checks the sha256 before it creates the session.
