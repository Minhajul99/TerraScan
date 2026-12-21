# ADR 0018: Label details: earlier burns, smoke and land cover gaps

- Status: Proposed
- Date: 2026-12-21
- Spec: §6.3 (label rules)
- Builds on: [ADR 0011](0011-severity-classes-and-label-rule.md), [ADR 0015](0015-smoke-mask.md)

## Context

ADR 0011 fixes the classes and the order of the label rules. Building the labels (T-2.3) raised three cases it does not cover:

- **Earlier burns.** NBAC merges the May 2025 Adam's Cove fire into the Kingston record (`2025_684`). That ground burned before the pre window, so the pre image already shows it burned. By the next summer it was greening up. Its median extended dNBR is −0.28, so the rule would label it Unburned, which is wrong. The M1 review found about 362 ha of it.
- **Smoke.** A pixel is marked `smoke_suspect` when all its clear views looked like smoke (ADR 0015). ADR 0011 only ignores pixels without data. On Kingston, 412 ha inside the perimeter were marked in the next-summer composite. Each had 4 to 9 views and was bright in all 11 scenes from June to September (blue reflectance 0.12 to 0.20, against about 0.05 for other land). That is bright ground, such as rock laid bare by a severe burn, and not smoke. Smoke also changes NBR little, because it is bright in blue and almost invisible in SWIR.
- **WorldCover gaps.** Rule 1 ignores water (WorldCover class 80). WorldCover can also have no data (0) at a pixel, and then we do not know if it is water.

## Decision

1. **Earlier burns are ignored.** For a fire listed in `EARLIER_BURNS` in `terrascan/labels/severity.py`, a reference composite is made from a window before the earlier burn. Water is left out, because its NBR changes a lot between years and the mean would spread that onto the shore. A pixel is ignored where dNBR from the reference to the pre composite, averaged over 5 × 5 pixels, is at least 0.27, plus a margin of 2 pixels around those, or where the reference has no data. The mean removes single noisy pixels, and the margin gives back the edges it shrinks. The ignore applies inside the perimeter and in the ring.
   - Only Kingston is listed, with summer 2024 (15 Jun to 15 Sep) as the reference. A whole summer gives more clear views than the same dates one year earlier, which had a median of one.
   - Other fires are added to the list by hand, after a check, like the reviewed dates of ADR 0017.
2. **Smoky pixels with few views count as no data.** In every composite used for labels, a `smoke_suspect` pixel with fewer than 3 views is treated like a pixel without data, so rule 1 ignores it. With 3 or more views it is taken as bright ground and keeps its label.
3. **No WorldCover data counts as water.** A pixel with WorldCover value 0 is ignored.
4. **Pixels belong to the perimeter by their centre.** A pixel is inside the NBAC polygon when its centre is inside. The ring is every pixel whose centre is within 2 km of the polygon and not inside it.
5. **Version.** `LABEL_VERSION` in `terrascan/labels/severity.py` starts at 1. Any change to the label rules or thresholds bumps it.

The rule order of ADR 0011 stays. Its rule 1 now reads: water, no WorldCover data, no data or smoke in any composite used, and earlier burns: Ignore (0).

## Alternatives considered

- **A general earlier-burn check on every fire:** finds other merged records without a list. Rejected for now: it needs one more composite per fire, and harvest or insects between the two windows would also be ignored. Revisit if the hand check in §9.2 finds more merged records.
- **A hand-drawn polygon of the May fire:** exact edges. Rejected: no published perimeter of the May fire was found, and drawing it by hand cannot be repeated.
- **Same dates one year earlier as the reference:** the M1 method. Rejected: a median of one clear view, so too noisy.
- **Ignore every smoky pixel:** the simplest rule. Rejected: on Kingston it removed 412 ha of what is most likely severely burned ground. Labels would then be biased against High.
- **Keep every smoky pixel:** more labels. Rejected: a pixel seen only once or twice may really be under smoke.

## Consequences

- On Kingston, 446 ha inside the perimeter are ignored as earlier burn, with a median extended dNBR of −0.22. Unburned inside the perimeter drops from 754 ha in the M1 review to 356 ha. Low, Moderate and High change by less than 5%.
- Regenerated ground from an earlier burn cannot be told from real unburned ground without a list entry. A merged record that nobody listed still gives some wrong Unburned labels.
- The label builder needs one more composite for each listed fire.
- Smoke that stays over a pixel for 3 or more views is kept in the labels. Its effect on NBR is small.
- The smoke rule of ADR 0015 also marks bright ground in the product. That is outside the labels, and is left for the hand check in §9.2.
