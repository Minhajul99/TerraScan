# Recovery after five fires in Newfoundland and Labrador

- Date: 2026-12-29
- Task: T-9.3 (spec §8.4)
- Method: [ADR 0024](../adr/0024-exposure-and-recovery.md)

## Result

**None of the five fires is back at the level of the forest nearby, not even after nine summers.** The worst burned ground of the oldest fire, `2017_5`, is at 0.05 of that level, and its Moderate ground at 0.12.

The table shows the recovery index for each summer after the fire: mean NBR of the burned class, divided by that of unburned forest 0.5 to 2 km away. 1.00 is the level of the forest. Below 0 the ground looks like bare or burned ground.

| Fire | Class | 1. | 2. | 3. | 4. | 5. | 6. | 7. | 8. | 9. |
|---|---|---|---|---|---|---|---|---|---|---|
| `2017_5` | Low | 0.37 | 0.52 | 0.52 | 0.49 | 0.48 | 0.40 | 0.44 | 0.47 | 0.48 |
|  | Moderate | -0.18 | 0.14 | 0.12 | 0.08 | 0.13 | 0.08 | 0.12 | 0.11 | 0.12 |
|  | High | -0.44 | -0.09 | -0.03 | -0.05 | 0.03 | 0.01 | 0.03 | 0.04 | 0.05 |
| `2019_5` | Low | 0.56 | 0.61 | 0.70 | 0.73 | 0.72 | 0.70 | 0.73 |  |  |
|  | Moderate | -0.03 | 0.10 | 0.35 | 0.40 | 0.33 | 0.29 | 0.33 |  |  |
|  | High | -0.17 | -0.04 | 0.26 | 0.33 | 0.22 | 0.17 | 0.23 |  |  |
| `2020_4` | Low | -0.04 | 0.04 | 0.26 | 0.27 | 0.17 | 0.26 |  |  |  |
|  | Moderate | -0.20 | -0.08 | 0.14 | 0.12 | -0.01 | 0.08 |  |  |  |
|  | High | -0.46 | -0.24 | 0.09 | 0.07 | -0.04 | 0.08 |  |  |  |
| `2022_261` | Low | 0.54 | 0.61 | 0.65 | 0.64 |  |  |  |  |  |
|  | Moderate | 0.09 | 0.30 | 0.39 | 0.34 |  |  |  |  |  |
|  | High | 0.01 | 0.31 | 0.40 | 0.33 |  |  |  |  |  |
| `2025_684` (Kingston) | Low | 0.10 |  |  |  |  |  |  |  |  |
|  | Moderate | 0.00 |  |  |  |  |  |  |  |  |
|  | High | -0.29 |  |  |  |  |  |  |  |  |

- **The classes mean something.** In four of the five fires the order stays Low, Moderate, High in nearly every summer. So the map from the first weeks says something about the years after. In `2022_261` Moderate and High are almost equal.
- **Most of the change comes early.** The index rises in the first two to four summers, and then hardly moves. `2019_5` reached its best values for Moderate and High in the fourth summer, and was lower after that.
- **Fires differ a lot.** After four summers, High is at 0.33 in `2019_5` and `2022_261`, but at -0.05 in `2017_5`. We did not look into the reasons.
- **Low is not harmless.** Its ground is at 0.26 to 0.73 in 2026, for the four fires with more than one summer.

## Green is not the same as recovered

| Fire | Class | NDVI, first summer | NDVI, summer 2026 | NBR, first summer | NBR, summer 2026 | NBR of the forest, 2026 |
|---|---|---|---|---|---|---|
| `2017_5` | Low | 0.57 | 0.62 | 0.18 | 0.27 | 0.56 |
|  | Moderate | 0.33 | 0.50 | -0.09 | 0.07 | 0.56 |
|  | High | 0.28 | 0.47 | -0.22 | 0.03 | 0.56 |
| `2019_5` | Low | 0.64 | 0.69 | 0.30 | 0.41 | 0.55 |
|  | Moderate | 0.38 | 0.57 | -0.02 | 0.18 | 0.55 |
|  | High | 0.30 | 0.52 | -0.09 | 0.13 | 0.55 |
| `2020_4` | Low | 0.35 | 0.47 | -0.02 | 0.11 | 0.43 |
|  | Moderate | 0.26 | 0.41 | -0.08 | 0.03 | 0.43 |
|  | High | 0.21 | 0.42 | -0.19 | 0.03 | 0.43 |

NDVI measures how green the ground is, and NBR also how much moisture and woody cover it has. In `2017_5` the NDVI of High went from 0.28 to 0.47, while its NBR stayed near 0. The ground is greener, but it does not look like forest. This is why the index uses NBR.

## Limits

- Five fires are too few to say what is normal in the province.
- Nobody has checked these places on the ground. The index does not say which plants grow there.
- The classes come from our own map. It is not always right, see [kingston.md](kingston.md).
- The weather of a summer moves the values. In 2025 the forest around `2020_4` was itself lower than in 2024 (NBR 0.37 against 0.43), and so was the burned ground.

## How it was made

- `2017_5`, `2019_5` and `2020_4`: on 2026-12-29 through the API on a laptop, with the outlines and dates of the fire list and the suggested windows. Every class had a clear view of over 99% of its pixels. The jobs took 104, 68 and 88 s for the recovery.
- `2022_261` and Kingston: from the [M6 review](M6.md), with the same pipeline version (0.2.0).
- To repeat it: start a job for the fire, and then choose Recovery.
