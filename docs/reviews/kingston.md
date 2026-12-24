# Kingston 2025: buildings in the burned area

- Date: 2026-12-24
- Task: T-6.5 (spec §8.3)
- Fire: NBAC `2025_684`, start and end dates and outline as in the fire list, windows as the API suggests them
- Method: [ADR 0024](../adr/0024-exposure-and-recovery.md)

## Result

The job lists **189 buildings as "likely affected"**. The official count is nearly 200 structures. The totals are close, but **this does not show that the method is accurate**:

- With the building data that existed when the fire started, the same job lists only 80.
- With the reference labels in place of our map, the same rule would list 691.

| Class | OSM (23 Dec 2026) | Microsoft (2019) | Together | Reported as |
|---|---|---|---|---|
| High | 34 | 6 | 40 | likely affected |
| Moderate | 75 | 12 | 87 | likely affected |
| Burned, severity unknown | 51 | 11 | 62 | likely affected |
| **Sum** | **160** | **29** | **189** | |
| Low | 1,074 | 237 | 1,311 | possibly affected |

Roads: 11.2 km in High, 9.3 km in Moderate, 0.7 km in severity unknown and 87.1 km in Low.

## Why the close total is partly luck

**1. The building data changed after the fire.**

| OSM extract | Likely affected | OSM | Microsoft |
|---|---|---|---|
| 1 Jan 2025, before the fire | 80 | 0 | 80 |
| 23 Dec 2026, after the fire | 189 | 160 | 29 |

Before the fire, OSM had almost no buildings here. Of the 579 listed buildings in all classes, 1 came from OSM. Today it is 1,234 of 1,500. A user in August 2025 would have seen 80, less than half of the official count.

**2. The map calls too much Low.** We looked up the reference label (extended dNBR, from the next summer) at each of the 1,500 listed buildings, with the same 10 m buffer and the same rule:

| Our map | Label: none or Unburned | Label: Low | Label: Moderate | Label: High |
|---|---|---|---|---|
| Low (1,311) | 243 | 511 | 486 | 71 |
| Moderate (87) | 1 | 20 | 52 | 14 |
| High (40) | 0 | 0 | 5 | 35 |
| Severity unknown (62) | 14 | 20 | 28 | 0 |

- 557 of the 1,311 buildings in Low are Moderate or High in the label. This is the weakness that the M4 and M5 reviews found.
- A map equal to the label would list 691 buildings, far more than were lost.

**3. The rule and the official count measure different things.** The rule asks whether burned land lies within 10 m of a building. Many houses survive that. The official count is of structures that were lost, and may include sheds that no dataset has. Of the 189 buildings, 81 are listed only because of the 10 m buffer, and 23 are smaller than 30 m².

## What this means

- The number is a list of places to check first, not an estimate of losses. The wording "likely affected" and the disclaimer stay on every view.
- The Low group is too large to be useful as a count, and it hides buildings in worse areas. The UI should show it apart from the others (T-7.6).
- The dates of the building data matter as much as the map. The API returns both, and the UI should show them next to the count.
- For a new fire, OSM may have few buildings. The Microsoft footprints are then the main source, and they are from 2019.
- Kingston was not used to choose or tune anything. Changing the rule or the model until this number fits would make the check worthless.

## How to repeat it

1. `python -m terrascan.exposure.assets 2026-12-23` (or `2025-01-01` for the state before the fire)
2. Start a job with the outline of `2025_684` and the suggested windows.
3. `GET /api/v1/jobs/{id}/assets`

Geofabrik keeps the extract of 1 January of each year, but daily ones only for a short time. The 2025-01-01 extract has no md5 file at Geofabrik.
