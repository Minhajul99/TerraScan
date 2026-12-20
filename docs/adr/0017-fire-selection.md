# ADR 0017: How fires are chosen for the dataset

- Status: Accepted
- Date: 2026-12-20
- Spec: §5.1 (windows), §6.2 (fire selection)
- Builds on: [ADR 0005](0005-nl-fires-held-out-for-testing.md), [ADR 0011](0011-severity-classes-and-label-rule.md), [ADR 0016](0016-fire-catalogue.md)

## Context

The spec asks for 200 to 400 fires, sampled across ecozones, each with clear images in the pre, post and next-summer windows. It leaves these points open:

- **Season.** 540 of the 4,681 candidate fires start before June. Their pre window is in winter or spring, before the leaves are out. Compared with a summer image, unburned ground then looks changed.
- **Season of a window.** A 45-day window often covers two seasons.
- **"The same dates in the previous year".** If pre and post are in different seasons, moving the pre window back by a year does not help, because it stays in its own season.
- **Doubtful dates.** 147 candidates have start dates that differ by more than 14 days between sources.
- **How to sample** across ecozones that have between 1 and 1,225 candidates.

## Decision

**Windows**

- The season of a window is the season of its middle day.
- When pre and post are in different seasons, the pre window becomes the **post window's dates, one year earlier**.
- When fewer than 70% of the pixels are clear in a normal pre window, the same pre dates one year earlier are tried.

**Dropped before looking at images**

| Reason | Rule |
|---|---|
| `missing_date` | No start or no end date |
| `dates_disagree` | Flagged in the catalogue, unless the dates were checked by hand. Kingston is the only one so far. |
| `post_not_summer` | The middle of the post window is not in June to September. The label compares with summer images, so autumn colours would count as burn. |
| `next_summer_not_over` | The next-summer window has not ended |

**Dropped after the image check:** `post_not_clear`, `pre_not_clear` or `extended_not_clear`, when less than 70% of the perimeter has a view without cloud or smoke. The check uses a 100 m grid.

**Sampling**

- Every NL fire that passes is used, for testing only.
- Outside NL the target is 330 fires, shared evenly over the ecozones. What a small ecozone cannot fill goes to the others.
- The order inside an ecozone is random but fixed: the hash of a seed and the fire ID.
- The result for every candidate is in `config/fire_selection.csv`.

- A fire whose images cannot be read is dropped as `check_failed`. One fire is affected: an image of `2022_93` is in the catalogue but missing from the storage.

**Result (run on 2026-12-20)**

| | Candidates | Dropped | Not sampled | Selected |
|---|---|---|---|---|
| NL (test only) | 54 | 11 | 0 | 43 |
| Outside NL | 4,627 | 979 | 3,318 | 330 |

- Nine ecozones give 33 fires each. Arctic Cordillera (1), Atlantic Maritime (9), Mixedwood Plains (1), Prairies (4) and Southern Arctic (18) have no more usable fires. Northern Arctic has none.
- 76 of the 373 fires use a pre window from the previous year.
- The NL fires include Kingston (`2025_684`).

## Alternatives considered

- **Sample in proportion to the number of fires:** closer to real life. Rejected: the spec asks for balance, and rare ecozones would get almost no fires.
- **Keep autumn post windows with a pre window from the previous autumn:** more fires. Rejected for now: the pre image is also used for the label, and an autumn image cannot be compared with the next summer.
- **Repair the 147 doubtful dates by hand:** keeps more fires. Rejected: there are enough others.
- **Check at 10 m:** exact. Rejected: far more data to read for the same yes or no.

## Consequences

- The model is trained on summer post images only. Results for fires that end in late September or later are outside what it was trained on, and the model card must say so.
- With a pre window from the previous year, harvest or another fire in between can look like burn. The label builder only uses the NBAC perimeter for burned classes, which limits this.
- The fires differ in size, so equal fires per ecozone does not mean equal pixels. The dataset report (T-2.7) counts pixels.
- Revisit if gate G2 is missed (fewer than 150 training fires or fewer than 5 NL fires), or if an ecozone has too few pixels.
