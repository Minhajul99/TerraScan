# Evaluation report

- Date: 2026-12-30
- Task: T-10.1 (spec §9)
- Models: optical [`sev-r34-1.0.0`](models/sev-r34-1.0.0.md) and radar [`sar-r34-1.0.0`](models/sar-r34-1.0.0.md)
- Test: 43 fires in Newfoundland and Labrador, 2017 to 2025. They were never used to train, tune or choose a model.

## Summary

| Question | Answer |
|---|---|
| Does the map show where it burned? | Yes. It finds 98% of the burned ground, and 90% of what it marks had burned. |
| Does it show how badly? | Roughly. Most mistakes are one class off, and the map shows about twice as much Low as there is. |
| Is the U-Net better than simple methods? | Clearly better than fixed dNBR thresholds. Against a Random Forest the lead is too small to be sure, and at Kingston the Random Forest is better. |
| Does radar help? | Yes, while smoke or clouds hide the ground. It finds only about half of the burned ground, and parts of Labrador have no radar images. |
| How soon is there a first image? | After 4 days (median). At Kingston after 12 days. |
| Can it count damaged buildings? | No. It lists places to check first. |

Two checks are still missing. **No person has compared the labels with pictures of the ground yet** (T-3.6). An AI model has done so, see [the check of the labels](#check-of-the-labels-by-an-ai-model). And **no practitioner has tried the app yet** (T-9.9).

## What the scores compare

The reference is another satellite measurement, not a visit to the place. The labels are classes of dNBR, the change in the ground between the summer before the fire and the summer after it, inside the official fire outline (NBAC). The models only see images from the first weeks after the fire. So the scores answer this question: how well do the first images predict what the next summer shows?

NBAC outlines also come partly from satellite images. A good score is therefore no proof that the map is right on the ground.

Mean IoU (mIoU) is the average over the classes of: pixels where map and label agree, divided by pixels where either has the class. 1 is perfect. A pixel without a prediction counts as a mistake.

| Fires | Number | Squares of 2.56 km |
|---|---|---|
| Training, across Canada | 280 | 4,960 |
| Validation, for choosing models | 50 | 844 |
| Test, Newfoundland and Labrador | 43 | 970 |

## Check of the labels by an AI model

Claude, an AI model, judged 300 random label pixels, 100 in each of three test fires. It looked at an aerial or satellite photo and at Sentinel-2 images from before the fire and from the next summer. It was unsure about 3 pixels, which are not counted.

| Fire | Same class | Same answer to "burned or not" |
|---|---|---|
| Kingston (2025_684) | 84% | 98% |
| 2024_577 | 79% | 92% |
| 2022_260 | 83% | 95% |
| All, 297 pixels | 82% | 95% |

| Label | Judged unburned | Low | Moderate | High |
|---|---|---|---|---|
| Unburned | 152 | 8 | 2 | 0 |
| Low | 4 | 6 | 6 | 0 |
| Moderate | 1 | 2 | 28 | 24 |
| High | 0 | 0 | 7 | 57 |

Where the ground burned is mostly clear. How badly it burned is not: about half of the Moderate labels were judged differently, mostly as High.

This is weaker evidence than a check by a person:

- The Sentinel-2 images are the same kind of data that the labels are made from, and the infrared view shares a band with them. So the two are not independent.
- The photo is from before the fire for all places at Kingston and for 85 of the 100 places in 2024_577. There it shows only what stood there before.
- The model did not see the labels while judging, with two exceptions: it knew the labels of the first two places, and how many pixels of each class every fire has.

## Severity from optical images

| Method | Test mIoU | Unburned | Low | Moderate | High |
|---|---|---|---|---|---|
| **U-Net (in use)** | **0.567** | 0.946 | 0.297 | 0.524 | 0.502 |
| Random Forest | 0.558 | 0.925 | 0.274 | 0.481 | **0.550** |
| Fixed dNBR thresholds | 0.483 | 0.917 | 0.168 | 0.376 | 0.472 |

The targets of the spec are met: at least 0.55, and better than both simple methods.

- **Fire by fire:** the U-Net beats the thresholds on 35 of 43 fires (Wilcoxon test, p < 0.001). It beats the Random Forest on 27 of 43, which could be chance (p = 0.14).
- **It varies a lot:** the score of a single fire lies between 0.22 and 0.70, with a median of 0.56.

What the map says for each class of the label:

| Label | No prediction | Unburned | Low | Moderate | High |
|---|---|---|---|---|---|
| Unburned | 1% | **95%** | 4% | 0% | 0% |
| Low | 1% | 4% | **72%** | 21% | 2% |
| Moderate | 1% | 0% | 18% | **63%** | 18% |
| High | 1% | 0% | 9% | 23% | **68%** |

Mistakes are mostly one class off. Low is rare, so the few percent of Unburned and the 18% of Moderate that land in it add up: the map shows 2.2 times as much Low as the labels.

## Burned area from radar

| Method | Test mIoU | Unburned | Burned |
|---|---|---|---|
| **U-Net (in use)** | **0.547** | 0.628 | 0.465 |
| Threshold | 0.310 | 0.524 | 0.096 |

- Over a quarter of the test pixels have no radar image, and they count as mistakes. Where radar exists, the mIoU is 0.729.
- It finds 53% of all burned ground. 80% of what it marks had burned.
- 11 of the 43 fires have no radar images in the test data. On the other 32, the U-Net beats the threshold 31 times.

The app uses the optical map wherever there is a clear view, and radar only for the rest.

## Case study: Kingston, 2025

![Kingston: the reference, the optical map and the radar map](reviews/m10/kingston.png)

*Both maps use images from the first weeks after the fire. White ground has no label, for example water.*

| Method | mIoU at Kingston |
|---|---|
| Random Forest | **0.552** |
| Fixed dNBR thresholds | 0.479 |
| U-Net (in use) | 0.421 |

**For severity, our model is the worst of the three here.** It shows well where the ground burned, but whole squares that are Moderate or High in the label come out as Low. The straight edges in the picture show that this happens square by square. We tried to fix this with a newly trained model. It was better on the validation fires but worse on the test fires, so it is not in use ([trials](reviews/optical-trials.md)). Radar does well here: mIoU 0.809, against 0.259 for the threshold.

**The first maps:** an image from day 12 gives a map that finds 57% of the burned ground. On day 15 it is 79%, and on day 30 it is 99%. Part of the ground burned only after the first images.

**Buildings:** the app lists 189 as "likely affected", and nearly 200 structures were lost. **The close numbers are partly luck.** With the building data from before the fire the list has 80, and with the reference labels as the map it has 691. The full study is in [kingston.md](reviews/kingston.md).

## Time to the first image

Days from the start of the fire to the first image that shows at least half of it, for the 43 test fires:

| | Median | Earliest | Latest | Fires without one |
|---|---|---|---|---|
| Radar | 8 | 1 | 33 | 7 |
| Optical | 9 | 1 | 30 | 0 |
| Whichever comes first | **4** | 1 | 30 | 0 |

27 of the 43 fires have an image within a week. An image appears in the catalogue some hours to two days after it was taken. All fires are in [first-estimate.md](reviews/first-estimate.md).

## Recovery

None of five fires is back at the level of the forest nearby, not even the oldest after nine summers. There, the worst burned ground is at 5% of that level. Five fires are too few to say what is normal. See [recovery.md](reviews/recovery.md).

## The app

| Check | Result |
|---|---|
| Map of 100 km², nothing prepared | 73 s (median), target 5 minutes |
| The same request again | 1.7 s (median), target 2 s. Only while the worker is awake: waking it takes about 40 s |
| 12 jobs at once | All finished ([load tests](reviews/load.md)) |
| Worker crashes during a job | The job still finishes ([test in the cloud](reviews/cloud-fault.md)) |
| Same input, same result | Yes, for the test scores and two whole maps ([reproducibility](reviews/reproducibility.md)) |
| Security | No high finding is open ([review](reviews/security.md)) |

## Limits

- **Labels:** made from satellite images. An AI model has checked 300 pixels, a person has not.
- **Place:** all test fires are in two landscapes, the Boreal Shield (14) and the Taiga Shield (29). The scores say little about the rest of Canada.
- **Season:** the models were trained on summer images only.
- **Severity:** too much Low, and visible edges between squares.
- **Buildings:** a pixel is 10 m wide, and building data may be old or missing. Many houses next to burned ground survive.
- **Choice of the model:** the ten training runs scored nearly the same on the validation fires. That does not mean they are equal here: a later model was 0.01 better on validation and 0.02 worse on the test fires. So small differences in this report mean little.

## How to repeat it

`python -m terrascan.ml.evaluate OPTICAL_RUN RADAR_RUN` gives the test scores, and `python -m terrascan.ml.baselines` those of the Random Forest. The run IDs are in the model cards. The commands for the other parts are in the linked reviews.
