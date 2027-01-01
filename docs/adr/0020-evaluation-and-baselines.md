# ADR 0020: Evaluation rules and baseline details

- Status: Accepted
- Date: 2026-12-21
- Spec: §7.1, §7.2, §7.4 (baselines), §9.1 (model accuracy), §6.5 (tracking)
- Builds on: [ADR 0011](0011-severity-classes-and-label-rule.md), [ADR 0019](0019-training-chips.md)

## Context

M3 sets the numbers the U-Nets must beat (gates G3 and G4). The comparison is only fair if every model is scored the same way. The spec leaves open:

- what happens to a labelled pixel where a model has no input data, for example no optical view or no radar pass;
- how mean IoU treats a class that does not occur;
- which way the radar threshold points, and what it is tuned for;
- the Random Forest settings, and whether its model file is kept;
- the MLflow store, since MLflow 3 phases out the plain-file store the plan names.

## Decision

**Scoring** (`terrascan/ml/metrics.py`)

- Ignore pixels (label 0) are left out of every metric.
- A labelled pixel without a prediction counts as a miss for its true class, and as a false alarm for no class. A model cannot raise its score by skipping hard pixels. The share of such pixels is reported as `no_prediction_share`.
- Mean IoU averages the classes that occur in the labels or the predictions. Optical mIoU is over classes 1 to 4, radar mIoU over Unburned and Burned. Radar "burned IoU" is reported as well.
- Every model is scored on the NL test tiles and on the validation tiles, overall and per fire. Kingston (`2025_684`) gets its own metric.

**Baselines** (`terrascan/ml/baselines.py`)

- dNBR thresholds: the classes of ADR 0011 on the initial dNBR, with no other rule.
- Random Forest: 100 trees, depth at most 20, at least 5 pixels per leaf, seed 0. It is trained on at most 50,000 training pixels per class, taken evenly over the training tiles with a fixed seed. Pixels missing any of the 25 features are not used, and get no prediction. The model is not saved, so no pickle file exists. Its scores and settings are in MLflow.
- Radar threshold: Burned where the VH log ratio is below the threshold, or above it. Both sides and thresholds from −6 to +6 dB in steps of 0.05 dB are tried. The pair with the best validation mIoU is kept.

**Tracking** (`terrascan/ml/tracking.py`)

- MLflow uses a local SQLite file and artifacts in `data/mlflow/`, unless `TERRASCAN_MLFLOW_TRACKING_URI` says otherwise. The MLflow UI is only ever run on localhost.
- Every run is tagged with the git commit, whether the tree had changes, the label and pipeline versions, and the sha256 of `config/split_tiles.csv` and `config/normalisation.json`. Since T-2.6, also with the DVC hash of the chips.

## Alternatives considered

- **Leave pixels without a prediction out of the score:** common in papers. Rejected: a radar model with gaps, or an optical model under smoke, would look better than it is, and the product has to say something for every pixel.
- **Mean IoU over all classes, with 0 for an absent class:** punishes a tile set that lacks a class. Rejected: the class mix differs between fires and splits, and the per-class IoU is reported anyway.
- **Tune the radar threshold for burned IoU only:** a threshold that calls everything burned can score well on a mostly burned set. Rejected for the balanced mean.
- **Keep the Random Forest as a joblib file:** reusable. Rejected: pickle files are a security risk (spec §15), and the baseline is only a number to beat.

## Consequences

- Radar scores on Labrador test fires are low wherever there is no VV/VH radar, because those pixels count as misses. The report shows `no_prediction_share`, so this is visible and not mistaken for poor modelling.
- The U-Nets in M4 must be scored with the same `Confusion` code.
- Changing a rule here changes every reported number, so it needs a new ADR and a rerun of all models.
