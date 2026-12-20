# ADR 0015: Find missed smoke by blue reflectance, scene by scene

- Status: Accepted
- Date: 2026-12-19
- Spec: §5.2 (Sentinel-2 composite), §7.5 (best-available layer), Q4

## Context

The Sentinel-2 scene classification (SCL) often misses smoke. The spec marked a pixel `smoke_suspect` when blue reflectance (B02) was above 0.25 and NBR was below −0.3. T-1.4 tested that rule on the 2025 Kingston scenes ([M1 review](../reviews/M1.md)).

- On 8 August 2025 smoke covered the whole scene, and the SCL called 97% of the fire area clear. The median B02 of the clear pixels was 0.175. On scenes without smoke it was 0.019 to 0.027.
- The old rule flagged 0.01% of the pixels on that day.
- Smoke is bright in blue and almost invisible in short-wave infrared. NBR therefore stays high under smoke, so a limit of NBR < −0.3 rejects the smoky pixels.

| B02 limit, no NBR condition | Flagged on 8 Aug (smoke) | Flagged on 3 Aug, 2, 7 and 22 Sep (no smoke) |
|---|---|---|
| 0.08 | 100% | 1.05 to 1.85% |
| 0.10 | 99.0% | 0.13 to 0.34% |
| 0.12 | 91.5% | 0.02 to 0.15% |
| 0.15 | 83.6% | 0 to 0.06% |

Percentages are shares of the pixels that the SCL calls clear.

## Decision

- A view of a pixel is **smoky when B02 > 0.10** after harmonisation. There is no NBR condition.
- The test runs **on each scene, before the median**. Smoky views are left out when the pixel has at least one smoke-free view.
- If every clear view of a pixel is smoky, the smoky views are used and the pixel is marked `smoke_suspect`. The best-available layer then uses radar there, as in §7.5.
- The rule applies to every window, not only the post window.

## Alternatives considered

- **Keep the NBR condition with a looser limit (NBR < 0):** Rejected: it flags 0.5% on 8 August at any B02 limit from 0.08 up.
- **Test the finished composite, as the spec said:** Rejected: one smoky scene then shifts the median of pixels that also have clean views.
- **B02 > 0.12:** fewer false alarms. Rejected: it misses 8.5% of the smoky pixels on 8 August, and a false alarm costs little because a clean view is normally available.
- **Drop smoky pixels like clouds:** simpler. Rejected: burned ground is visible through thin smoke in B8A and B12, so a marked result is more useful than none when radar has no pass.

## Consequences

- The limit comes from one fire. Check it on training fires in M2, above all over bright soil, rock and farmland.
- Snow is bright in blue and is marked as smoke. The season rule (§5.1) already warns about winter windows.
- Bright roofs and bare rock can be marked by mistake. They are covered by radar in the best-available layer.
- Thin haze below the limit still passes.
- `PIPELINE_VERSION` covers this rule, so a later change needs a version bump.
