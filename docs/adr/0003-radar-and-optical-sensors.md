# ADR 0003: Use both Sentinel-1 radar and Sentinel-2 optical

- Status: Accepted
- Date: 2026-12-15
- Spec: §5.2 (S2 composite), §5.3 (S1 composite), §7.4 (radar model), §7.5 (best-available layer)

## Context

The product's value is a fast first estimate while a fire is active or just over. At that time:

- **Smoke and cloud** often cover the area. Sentinel-2 (optical) cannot see through them, and its cloud mask often misses thick smoke.
- **Sentinel-2** gives 10 m multispectral data and the standard burn severity index (dNBR). It is the best source when the sky is clear.
- **Sentinel-1** (C-band radar) sees through smoke, cloud and darkness. Backscatter changes when vegetation burns, so it can show burned versus unburned. It cannot give the same severity detail.

Both are free, at 10 m, on the Microsoft Planetary Computer.

## Decision

Use **both sensors**, each for what it does best.

- Sentinel-2 L2A for burn severity (4 classes) and recovery.
- Sentinel-1 RTC (VV, VH) for an early burned/unburned map.
- A **best-available layer** per pixel: optical severity where the post-fire optical view is clear and not smoke-suspect, otherwise radar burned/unburned, shown as "burned, severity unknown".
- Each result records the newest image date for each sensor.
- A fusion model (one model with both inputs) is a stretch goal only.

## Alternatives considered

- **Optical only:** simpler, with one model. Rejected: no answer while smoke covers the area, which is exactly when the product is needed (the Kingston fire was smoke-covered for days).
- **Radar only:** always available. Rejected: no reliable 4-class severity, and recovery tracking needs optical indices.
- **Fusion model in v1:** potentially more accurate. Rejected for v1: it needs paired training data from both sensors with matching dates, and it is harder to debug. Separate models plus a rule-based layer are easier to evaluate.

## Consequences

- Two preprocessing paths, two models and two sets of baselines to build and evaluate.
- Per-tile processing roughly doubles (4 composites instead of 2), which puts the 5-minute NFR at risk (spec §10.7, gate G1).
- Radar needs care: same relative orbit for pre and post where possible, terrain correction (RTC) and speckle.
- Users see which sensor each pixel came from, so a radar-only area is never mistaken for a severity estimate.
- Revisit if Sentinel-1 RTC coverage or latency for NL is poor (spec Q3).
