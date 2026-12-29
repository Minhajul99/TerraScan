# Case study: the Kingston fire of 2025

- Date: 2026-12-24 (buildings), 2026-12-29 (first maps)
- Tasks: T-6.5 (spec §8.3) and T-9.1 (spec §9.3)
- Fire: NBAC `2025_684`, start and end dates and outline as in the fire list, windows as the API suggests them
- Method: [ADR 0024](../adr/0024-exposure-and-recovery.md)

## Summary

| Question | Answer |
|---|---|
| When could the first map be made? | From an image of 15 August, 12 days after the start, by radar. Optical followed on 18 August. |
| How good was it? | The first map found 57% of the ground that burned in the end. On 18 August it was 79%, and on 2 September 99%. |
| Is the severity right? | Only roughly. The map shows well where it burned, but calls too much of it Low or Moderate (mIoU 0.421, against 0.567 over all NL test fires, see the [M4 review](M4.md)). |
| Does the number of buildings fit? | 189 "likely affected" against nearly 200 lost structures. The close total is partly luck. |

## The first maps

The fire started on 3 August and was over on 25 August. We made the maps that a user would have got on five days, with the code of the worker. The images after the fire start on 4 August for the first two maps, and on 25 August for the others, as the API suggests for a fire that is over. We compared burned or not with the labels of the next summer.

| Images until | Map | Mapped | Burned ground found | Marked ground right | IoU |
|---|---|---|---|---|---|
| 15 Aug, day 12 | radar | 100% | 46% | 92% | 0.44 |
| | optical | 71% | 30% | 97% | 0.30 |
| | **both** | 100% | 57% | 94% | **0.55** |
| 18 Aug, day 15 | radar | 100% | 46% | 92% | 0.44 |
| | optical | 94% | 75% | 96% | 0.72 |
| | **both** | 100% | 79% | 96% | **0.77** |
| 27 Aug, day 24 | radar | 100% | 64% | 95% | 0.62 |
| | optical | 0% | none | none | none |
| | **both** | 100% | 64% | 95% | **0.62** |
| 2 Sep, day 30 | radar | 99% | 68% | 95% | 0.66 |
| | optical | 100% | 99% | 97% | 0.96 |
| | **both** | 100% | 99% | 97% | **0.96** |
| 24 Sep, day 52 | radar | 100% | 88% | 95% | 0.84 |
| | optical | 100% | 99% | 96% | 0.96 |
| | **both** | 100% | 99% | 96% | **0.96** |

- **What an early map marks as burned is reliable, what it leaves out is not.** On every day at least 92% of the marked ground had burned. But the first map misses almost half of the burn.
- **Not every miss is a mistake.** The labels show the whole burn, and part of it burned only after 15 August. We cannot say how much.
- **One radar pass is not enough.** On 27 August the fire was over, and radar still found only 64%. With all passes until 24 September it found 88%.
- **Radar and optical together beat either one** in the first two weeks, when smoke and clouds hid part of the fire. As soon as there is a clear optical image of the whole burn, radar adds hardly anything.
- **The map can get worse for some days.** The suggested dates after the fire begin on its last day. So the map of 27 August no longer uses the good optical image of 18 August, and falls from 0.77 to 0.62. A user can choose earlier dates by hand.
- **The days are those of the images.** A scene appears in the catalogue some hours to two days later ([first-estimate.md](first-estimate.md)). So here the first map would have come almost two weeks after the start. It could not have helped in the first days.

Scored on the 41 test tiles of this fire: 86 km² burned and 65 km² unburned ground with a label. The score is IoU of the class burned, so it cannot be compared with the mIoU of the M4 review. To repeat it: `python -m terrascan.ml.early_maps`, about 5 minutes. For the days: `python -m terrascan.ml.first_estimate 2025_684`.

## Buildings in the burned area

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
