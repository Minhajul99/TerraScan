# ADR 0005: Hold out all Newfoundland and Labrador fires for testing

- Status: Accepted
- Date: 2026-12-15
- Spec: §6.4 (splits), §9.1 (model accuracy)

## Context

A test set must show how the model performs where it will be used. If test tiles come from the same fires (or the same area) as training tiles, neighbouring pixels are nearly identical, and the score is inflated. This is spatial leakage.

The product targets NL, and the Kingston 2025 fire is the case study.

## Decision

**Every fire whose centroid is in NL is test-only.** Kingston 2025 is included.

- NL fires are never used for training, validation, hyperparameter tuning or normalization statistics.
- Splits are made **per fire**, never per random tile.
- Any non-NL training tile within 10 km of an NL fire is dropped.
- Fire IDs for each split are frozen in `config/splits.toml` at the end of M2, and a test asserts that no fire or tile appears in two splits.

## Alternatives considered

- **Random tile split:** the common default. Rejected: neighbouring tiles from the same fire end up in train and test, so scores look better than they are.
- **Random fire split across all of Canada, NL included in training:** more training data. Rejected: it no longer tests the target region, and Kingston might leak into training.
- **Cross-validation by province:** stronger statistics. Rejected for v1: too much training time on free GPUs. It can be a stretch analysis.

## Consequences

- The reported scores are an honest measure of performance on NL fires the model has never seen.
- The NL test set is small (target ≥ 5 labelled fires, gate G2), so per-class results will have wide uncertainty. The report must say so.
- The CI regression set must come from validation fires, never test fires, or the test set would leak through model selection.
- Nobody may "just check" a model on NL fires during development. Only the final evaluation uses them.
