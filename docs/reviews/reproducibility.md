# Reproducibility audit of three results

- Date: 2026-12-29
- Task: T-9.8 (spec §13: result → model version → MLflow run → DVC hash)
- Code: commit `d07068d`

## Result

**All three results lead back to their data, and all three could be made again.** No link of the chain is missing. Two links are weaker than they should be: the commit of the training runs, and the only copy of the training data (solved since, see below).

| Result | Chain | Made again |
|---|---|---|
| 1. Map of the Kingston fire on the live website, 100 km² | Complete | Same class in every pixel, same areas, same numbers of buildings and roads |
| 2. Map of the fire `2022_260` in central Newfoundland, 143 km², stored on 2026-12-26 on the local computer | Complete | All 7 map files are identical, byte for byte |
| 3. Test scores of the models in the [M4 review](M4.md) | Complete | All 83 numbers are identical |

## The chain

Results 1 and 2 store the versions `sev-r34-1.0.0`, `sar-r34-1.0.0` and pipeline `0.2.0`. Result 3 is the MLflow run `0898d164`, which stores the IDs of the two training runs.

| Link | Optical model | Radar model | Check |
|---|---|---|---|
| Model version | `sev-r34-1.0.0` | `sar-r34-1.0.0` | Same entry in the live database, the local database and `config/models.toml` |
| ONNX file, sha256 | `8f7d1bab…` | `5252e9a6…` | The file in Azure, the local file and the entry match |
| MLflow run | `120f6f09…` | `c1db29b2…` | Both runs exist, with settings, scores and tags |
| Weights of the run, sha256 | `c802d007…` | `01cfc595…` | The files match. Exported again, they give exactly the same ONNX files |
| Split and statistics files, sha256 | `526d578c…`, `377379ff…` | The same | Match `config/split_tiles.csv` and `config/normalisation.json` |
| Training data, DVC hash | `4bef1771….dir` | The same | Each of the 14,677 files was read again and matches |

The DVC hash of the models (`a9ccd31d….dir`, 19 files) matches too.

## How the results were made again

- **Maps:** in the separate containers of the load tests, with an empty cache. So the satellite images were fetched again and every square was computed again.
- **Scores:** the evaluation ran again on all test and validation tiles, and the output was compared with the stored run. Nothing was written to MLflow. The score of the Random Forest is not one of the results computed again: the evaluation reads it from its own run.

In result 1, the certainty differs by one step (1%) in 7 of 1.6 million pixels. The live map was computed on another processor, and rounding in the last digits is the likely reason.

## Weak points

1. **The training runs name a commit that is not exactly their code.** Both are tagged `043924a` with uncommitted changes. The M4 review and the [model card](../models/sev-r34-1.0.0.md) say that the code was then committed as `1848a4e`. This audit could not prove it: the first epoch was trained again with both versions, and the results were too close to tell them apart.
2. **Training again would not give exactly the same model.** The same first epoch, trained twice, gave a validation mIoU of 0.484 and 0.472. The stored run has 0.479. So the file with the weights is what must be kept.
3. **There was only one copy of the training data and of MLflow.** Solved later the same day: both are now also in a private container in Azure (T-2.6, [cloud.md](../cloud.md)). At the time of the audit, DVC had no second storage place. The 14.9 GB of training tiles, the MLflow runs and the weights of the radar model were only on one computer.
4. **The DVC hash was added to the runs afterwards,** on 2026-12-24, and the runs say so. The newest training tile is older than the first training run, so the hash fits.
5. **The maps depend on outside archives.** The satellite images come from the Planetary Computer. A map can only be made again as long as they are there and unchanged. The map stores the date of the building and road data, but these source files are not in DVC.

## Advice

- After each training, run `dvc push` and copy `data/mlflow` to Azure again. Nothing does this automatically.
- Train only from a clean tree, as the M4 review already says. The code does not enforce this yet.

## Limits

- Three results out of all. No recovery map was checked.
- The training was not repeated in full.
