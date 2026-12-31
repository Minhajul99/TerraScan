# Is a new optical model worth it?

- Date: 2026-12-30
- Task: T-9.10
- Fires: the 50 validation fires (844 squares). No test fire was used, Kingston included.
- Code: [t-9.10-optical-trials.ipynb](../../notebooks/t-9.10-optical-trials.ipynb)

## Decision

**Yes: train the optical model again with milder class weights.** The gain is small but holds for two different random starts, and the map shows less false Low.

**Large training crops are not needed.** The M6 review expected them to help. They did not.

**The square edges need another fix:** give the model more of the surroundings when it makes a map, 512 instead of 320 pixels. This works for the live model too, but it changes the spec, so it is a task of its own (T-9.12).

## The trials

The loss counts mistakes in rare classes more, and Low is the rarest. "Milder" uses the square root of these class weights. Each trial is one training of 30 rounds.

| Model | Crop | Class weights | mIoU | Low, map / label | Extra changes at square edges |
|---|---|---|---|---|---|
| Live model | 256 | full | 0.620 | 1.65 | 3.5 |
| Control | 256 | full | 0.621 | 1.75 | 1.4 |
| **Milder** | 256 | milder | **0.631** | 1.41 | 3.1 |
| **Milder, other random start** | 256 | milder | **0.634** | 1.30 | 1.7 |
| Large crops | 512 | full | 0.618 | 1.77 | 2.5 |
| Large crops, milder | 512 | milder | 0.631 | 1.30 | 1.9 |

- **Low, map / label:** 1 means as much Low as the labels have.
- **Extra changes at square edges:** how much more often the class changes between two squares than inside one, in percentage points. 0 means no visible edges.

What this shows:

- **The score gain is real, but small.** Both milder models beat the control on 39 and 42 of the 50 fires, and the live model on 36 and 35 (Wilcoxon test, p < 0.01).
- **Low improves, High and Moderate stay about the same.** There is still 30 to 40% too much Low.
- **The edges differ by chance** between models with the same settings. So a single training says nothing about them.

## A larger input

| Model | Input 320 | Input 512 | mIoU with 512 |
|---|---|---|---|
| Live model | 3.5 | 0.7 | 0.618 |
| Milder | 3.1 | 1.0 | 0.630 |
| Milder, other random start | 1.7 | 0.3 | 0.633 |
| Large crops, milder | 1.9 | 0.3 | 0.630 |

The middle columns are the extra changes at square edges. They nearly disappear, and the score stays the same. On a laptop processor the model takes 0.46 s per square instead of 0.24 s. The worker would also have to prepare up to 2.6 times as many pixels per square. How much slower a whole map gets has not been measured.

## Limits

- The best round of each training was chosen on the same fires, so all scores look a little better than they are. This is the same for every row.
- A better score here does not promise a better map at Kingston. That will only show in the one test after the training.

## Next steps

1. **T-9.11:** `python -m terrascan.ml.train optical --epochs 30 --patience 30 --dice-weight 2.0 --class-weight-power 0.5`, from a clean tree. Then the test scores once, and the gate. It goes live only if the test score is not worse than that of the live model.
2. **T-9.12:** decide on the 512 pixel input. First measure how much longer a map takes.
