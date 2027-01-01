# ADR 0011: Severity classes and label rule

- Status: Accepted. Rule 1 ignores more cases since [ADR 0018](0018-label-details.md).
- Date: 2026-12-19
- Spec: §6.3 (label rules), §5.4 (indices), §9.1 and §9.2 (evaluation)

## Context

There are no field-measured burn severity maps for most Canadian fires, so training labels must come from satellite data. The simplest source is to threshold dNBR. That creates a trap:

- Baseline 1 (§7.1) is a dNBR threshold on the initial post-fire images.
- If the labels were made by thresholding dNBR on those same images, the baseline would be the labeller. It would score close to perfect, and every comparison against it would be meaningless.

Other facts:

- The product's use case is rapid: an estimate within weeks of the fire, from the **initial** post-fire window.
- Severity measured in the **next growing season** (the extended assessment) is standard practice. It shows lasting damage after delayed tree death and green-up, and it uses different images from the initial window.
- NBAC gives a burned-area polygon for each Canadian fire, but no severity.
- The radar model (§7.4) can only separate burned from unburned, not four severity levels.
- Land outside a fire perimeter can change for other reasons (harvest, insects, flooding), so a dNBR change there is not proof of fire.

## Decision

**Inputs and labels come from different images.**

- **Model and baseline inputs** use the **initial assessment**: the pre window, plus a post window within 30 days of the fire end date.
- **Severity labels** use the **extended assessment**: dNBR between the same pre composite and a composite from the next growing season, 15 Jun to 15 Sep of year Y+1, where Y is the fire year.
- No label pixel may be computed from an image that is also in that fire's initial post window.

**Classes.** dNBR is unscaled (`NBR_pre − NBR_post`, §5.4), not ×1000. The bins follow Key & Benson, with their moderate-low and moderate-high bins merged into one Moderate class. Each bin includes its lower edge and excludes its upper edge.

| Class | ID | Extended dNBR, inside the NBAC polygon |
|-------|----|----------------------------------------|
| Ignore | 0 | (see the rules below) |
| Unburned | 1 | dNBR < 0.10 |
| Low | 2 | 0.10 ≤ dNBR < 0.27 |
| Moderate | 3 | 0.27 ≤ dNBR < 0.66 |
| High | 4 | dNBR ≥ 0.66 |

**Where labels apply.** These rules are applied in this order:

1. Water (ESA WorldCover class 80) and nodata in any composite used: **Ignore (0)**.
2. Inside the NBAC polygon: the class from the table above. Unburned islands inside the perimeter are labelled 1.
3. In a ring 0 to 2 km outside the NBAC polygon: **Unburned (1)** if extended dNBR < 0.10, otherwise **Ignore (0)**.
4. Everything else: **Ignore (0)**.

**Radar labels** come from the optical labels: Unburned (1) = optical class 1. Burned (2) = optical classes 2, 3 and 4. Ignore (0) otherwise.

Ignore pixels are left out of the loss and out of every metric.

## Alternatives considered

- **Label from initial dNBR:** the same images the model sees. Rejected: this is the circular case above. Baseline 1 would always win.
- **NBAC polygon only (burned or unburned):** simple and independent of dNBR. Rejected: no severity levels, and the product's main output is severity.
- **Field CBI plots:** real ground truth. Rejected: very few plots exist in Canada, almost none in NL. They are not enough to train on.
- **Key & Benson's five burned classes (with moderate-low and moderate-high):** finer detail. Rejected: the border between the two moderate bins is not reliable without field calibration, and fewer classes give each class more pixels.
- **RdNBR or RBR (relative indices):** less biased in sparse vegetation before the fire. Rejected for v1: the thresholds for them are less established in boreal forest. They can be compared in a stretch analysis.
- **Label all pixels outside NBAC as Unburned:** many more Unburned pixels. Rejected: harvest and other disturbance outside the perimeter would be taught as "unburned with a big dNBR drop", which is wrong.

## Consequences

- Baseline 1 and the models are scored against labels that neither of them saw. The comparison is fair.
- A fire can only be used once its next growing season has a clear composite (§6.2). Fires from the latest season are not usable until the following summer. Kingston 2025 gets labels from summer 2026.
- The model learns to predict lasting severity from early images. Some early-to-lasting change (delayed tree death, fast green-up) will show up as model error, not label error.
- NBAC is itself partly derived from satellite burn indices, so it is not fully independent ground truth. The evaluation report must say this, and the hand check in §9.2 measures label quality.
- The thresholds are fixed constants in the label code with unit tests at each edge (0.10, 0.27, 0.66). Changing them changes every label, so it needs a new ADR, a new label version in DVC and retraining.
- Revisit if the §9.2 hand check finds label agreement too low, or if a usable CBI dataset for eastern Canada appears.
