# Time to first estimate: radar against optical

- Date: 2026-12-29
- Task: T-9.2 (spec §5.5, §9.3)
- Fires: all 43 NL test fires, 2017 to 2025. Nothing was chosen or tuned with them.
- Kingston in detail: [kingston.md](kingston.md)

## Result

**Radar is not faster in general.** Over all fires the first usable radar image comes after 8 days (median) and the first optical one after 9 days. Having both is what helps: with whichever comes first, the median is 4 days, and 27 of the 43 fires have an image within a week.

| Days from the first day | Median | Earliest | Latest | Fires without a look |
|---|---|---|---|---|
| Radar, after the first day | 8 | 1 | 33 | 7 of 43 |
| Optical, after the first day | 9 | 1 | 30 | 0 of 43 |
| Radar, after the last day | 18 | 3 | 40 | 7 of 43 |
| Optical, after the last day | 17 | 2 | 30 | 2 of 43 |

- First after the first day: radar in 17 fires, optical in 22, both on the same day in 4, neither in 0.
- First after the last day: radar in 16 fires, optical in 24, both on the same day in 2, neither in 1.

- **Radar helps most where clouds or smoke stay.** In 11 fires, Kingston not among them, it came at least 5 days before the first optical image. At Kingston it came 3 days earlier, and 6 days earlier for the whole burn.
- **Parts of Labrador have no radar.** 7 fires never got a radar look, all of them in Labrador. For 6 of them the catalogue has no Sentinel-1 pass at all, and for `2023_594` only passes in a wide mode with HH/HV, which our model cannot use.
- **Radar was slowest from 2022 to 2024,** probably because one of the two satellites failed in December 2021 and the next one was launched in December 2024. The median for radar is 12 days for the 29 fires of 2022 to 2024, and 4 days for the 10 fires of 2025. For optical it is 9 and 5 days.
- **Waiting for the whole burn takes longer:** 18 days for radar and 17 for optical, because the fire has to end first.

## How it is measured

- `python -m terrascan.ml.first_estimate` looks at every pass from the first day of the fire until 30 days after its last day, on a 100 m grid.
- A look counts when it shows at least half of the fire. Radar needs VV and VH. Optical needs pixels without clouds and smoke, with the masks of the pipeline.
- Days count from the first day of the fire. "After the first day" is the first look at a fire that may still grow. "After the last day" shows the whole burn. An image from the first or the last day itself does not count, because it may be older than the fire.

## Limits

- **The days are those of the images, not of the map.** A scene needs time to appear in the catalogue. For Sentinel-2 over NL this was a median of 35 hours, and for Sentinel-1 a single check gave less than 10.3 hours ([M1 review](M1.md)).
- The outline is the final one. Early in a fire nobody knows it, and part of that ground had not burned yet.
- The dates come from fire agencies and hotspots, and can be wrong by some days.
- A look shows the ground. It does not say how good the map from it is. For Kingston that is in [kingston.md](kingston.md).

## All fires

Days from the first day of the fire. "none" means no look until 30 days after its last day.

| Fire | First day | Lasted (days) | Area (km²) | Radar | Optical | Radar, whole burn | Optical, whole burn |
|---|---|---|---|---|---|---|---|
| `2017_5` | 2017-06-28 | 14 | 5.2 | 9 | 18 | 21 | 18 |
| `2019_5` | 2019-07-29 | 0 | 2.6 | 4 | 16 | 4 | 16 |
| `2020_4` | 2020-08-11 | 6 | 12.1 | 7 | 4 | 7 | none |
| `2020_907` | 2020-08-14 | 1 | 1.3 | 1 | 2 | 6 | 2 |
| `2022_260` | 2022-07-24 | 15 | 142.0 | 12 | 9 | 19 | 29 |
| `2022_261` | 2022-07-24 | 15 | 50.4 | 12 | 9 | 19 | 29 |
| `2022_1282` | 2022-07-31 | 5 | 2.1 | 12 | 2 | 12 | 10 |
| `2022_1287` | 2022-08-21 | 0 | 2.9 | 11 | 29 | 11 | 29 |
| `2022_1478` | 2022-08-24 | 0 | 1.5 | 8 | 3 | 8 | 3 |
| `2022_263` | 2022-08-24 | 0 | 4.5 | 8 | 3 | 8 | 3 |
| `2023_589` | 2023-06-03 | 1 | 14.9 | 3 | 10 | 3 | 10 |
| `2023_590` | 2023-06-12 | 14 | 65.3 | 11 | 18 | 23 | 18 |
| `2023_593` | 2023-06-24 | 2 | 16.3 | none | 9 | none | 9 |
| `2023_586` | 2023-06-25 | 2 | 36.8 | 12 | 12 | 12 | 12 |
| `2023_592` | 2023-06-25 | 12 | 8.8 | none | 10 | none | none |
| `2023_594` | 2023-07-05 | 9 | 40.8 | none | 30 | none | 30 |
| `2023_305` | 2023-07-06 | 3 | 3.9 | 33 | 2 | 33 | 7 |
| `2023_591` | 2023-07-10 | 3 | 6.5 | 7 | 3 | 7 | 5 |
| `2024_574` | 2024-06-09 | 22 | 8.9 | none | 26 | none | 26 |
| `2024_569` | 2024-06-13 | 25 | 42.2 | 4 | 19 | 40 | 29 |
| `2024_570` | 2024-06-13 | 18 | 14.3 | 4 | 19 | 40 | 19 |
| `2024_568` | 2024-06-14 | 10 | 50.6 | 3 | 30 | 39 | 30 |
| `2024_577` | 2024-06-20 | 6 | 158.3 | none | 2 | none | 17 |
| `2024_1510` | 2024-06-21 | 3 | 1.0 | 3 | 2 | 15 | 12 |
| `2024_565` | 2024-07-03 | 0 | 1.4 | none | 2 | none | 2 |
| `2024_553` | 2024-07-08 | 6 | 101.7 | 6 | 4 | 18 | 24 |
| `2024_576` | 2024-07-08 | 6 | 30.5 | 32 | 4 | 32 | 21 |
| `2024_1507` | 2024-07-09 | 0 | 2.1 | 28 | 14 | 28 | 14 |
| `2024_563` | 2024-07-09 | 5 | 20.1 | 2 | 10 | 14 | 10 |
| `2024_564` | 2024-07-09 | 5 | 5.1 | 2 | 2 | 14 | 12 |
| `2024_1509` | 2024-07-13 | 1 | 1.3 | 27 | 27 | 27 | 27 |
| `2024_575` | 2024-07-13 | 0 | 2.6 | 27 | 19 | 27 | 19 |
| `2024_1506` | 2024-08-27 | 11 | 2.7 | 3 | 8 | 20 | 30 |
| `2025_678` | 2025-05-29 | 0 | 17.7 | none | 17 | none | 17 |
| `2025_681` | 2025-06-17 | 8 | 9.8 | 4 | 5 | 9 | 20 |
| `2025_942` | 2025-07-05 | 1 | 1.1 | 3 | 5 | 3 | 5 |
| `2025_683` | 2025-07-14 | 6 | 17.0 | 1 | 5 | 8 | 18 |
| `2025_946` | 2025-07-15 | 2 | 1.7 | 15 | 17 | 15 | 17 |
| `2025_677` | 2025-07-19 | 2 | 14.8 | 3 | 8 | 3 | 8 |
| `2025_684` | 2025-08-03 | 22 | 95.4 | 12 | 15 | 24 | 30 |
| `2025_682` | 2025-08-05 | 9 | 13.9 | 3 | 1 | 15 | 11 |
| `2025_947` | 2025-08-08 | 8 | 4.1 | 5 | 5 | 10 | 12 |
| `2025_685` | 2025-08-11 | 2 | 2.9 | 4 | 2 | 4 | 22 |
