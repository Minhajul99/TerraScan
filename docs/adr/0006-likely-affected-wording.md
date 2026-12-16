# ADR 0006: Report buildings as "likely affected", never "destroyed"

- Status: Accepted
- Date: 2026-12-15
- Spec: §8.2 (exposure step), §15.5 (sensitive outputs)

## Context

Satellite pixels are 10 m × 10 m. A typical house is smaller than one or two pixels. The model can say that a building lies in a severely burned area. It cannot say whether that building survived.

The outputs will be read by evacuated residents, emergency managers and insurers. If the app says "destroyed" and the house survived (or the reverse), people may make harmful decisions. A list of empty, damaged homes during an evacuation could also be misused.

## Decision

- Buildings in **Moderate, High or "Burned, severity unknown"** areas are reported as **"likely affected"**.
- Buildings in **Low** areas are reported as **"possibly affected"**.
- The words "destroyed" or "damaged" are never used for a single building, in the UI, API field names, exports or reports.
- Every damage view and export shows: "Likely affected, from 10 m satellite data. Not a damage assessment."
- A building's class is the **maximum** severity within a 10 m buffer of its footprint. This is the conservative choice.
- Affected-asset results are visible only to the job owner. No addresses or personal data are stored or shown.

## Alternatives considered

- **"Destroyed / damaged / intact":** clearer to read. Rejected: the data cannot support it, and it would claim more than we know.
- **A per-building damage probability:** more information. Rejected: there are no building-level labels to calibrate it, so the number would look precise without being right.
- **Majority severity under the footprint:** less sensitive to edge pixels. Rejected: it can miss a building at the edge of a burn, which matters more than a false alarm for a first estimate.

## Consequences

- The product stays honest about what 10 m data can show.
- The Kingston comparison with the official ~200 structures counts "likely affected", not "destroyed". The gap is reported as is.
- A test checks the API schema and UI strings for the forbidden words (T-6.8).
- Revisit if very high-resolution imagery is added later. Building-level assessment would then need its own ADR.
