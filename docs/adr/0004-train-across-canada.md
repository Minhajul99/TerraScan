# ADR 0004: Train on wildfires across Canada

- Status: Accepted
- Date: 2026-12-15
- Spec: §6.2 (fire selection), §6.4 (splits)

## Context

Deep learning needs many labelled examples. Newfoundland and Labrador has relatively few large fires each year compared with other provinces. Training on NL alone would give too few burned pixels, especially in the High severity class, and the model would overfit to a handful of fires.

NBAC provides burned-area polygons for all of Canada in one consistent product, and Sentinel-2 and Sentinel-1 cover the whole country.

## Decision

Train on **fires from across Canada** (outside NL), 2017–2024, plus 2025 once NBAC publishes it.

- Fires between 1 km² and 2,000 km². Large fires are cut into tiles.
- Sampled across ecozones (target 200–400 fires), so the Western boreal does not dominate.
- A fire is kept only if it has clear pre, initial-post and extended-assessment composites (≥ 70% valid pixels each).
- Validation is 15% of the non-NL fires, chosen per fire and stratified by ecozone.

## Alternatives considered

- **NL fires only:** matches the target region. Rejected: too few fires, and it would leave no independent test set.
- **Global data (other countries):** even more data. Rejected: different ecosystems and fire regimes, no consistent label source like NBAC, and much more data handling.
- **Pretrain on a public burn dataset, fine-tune on Canada:** possible later. Not needed for v1, and it adds a second label definition to reconcile.

## Consequences

- Enough training data for a 4-class U-Net and the radar model.
- The data pipeline must handle many UTM zones and regions (spec §4).
- Data volume grows: chips are tracked with DVC and stored in Blob, never git.
- The model is trained mostly on other ecosystems, so the NL test (ADR 0005) is a real test of geographic generalization.
- Revisit if the ecozone mix turns out to hurt NL accuracy. An option then is to weight Atlantic and boreal-shield fires more.
