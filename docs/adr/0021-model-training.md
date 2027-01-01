# ADR 0021: Training the U-Nets locally, export and the model gate

- Status: Accepted. The gate runs in the CI too ([ADR 0046](0046-model-check-in-the-ci.md)).
- Date: 2026-12-21
- Spec: §7.3, §7.4 (models), §7.6 (export and serving), §9.1 (CI model gate), §15 (untrusted files)
- Builds on: [ADR 0019](0019-training-chips.md), [ADR 0020](0020-evaluation-and-baselines.md)

## Context

The spec says the U-Nets are trained on Colab or Kaggle GPUs. Since then:

- The training chips are about 14 GB on the developer's disk (ADR 0019). Colab and Kaggle would need them uploaded again for every session, and their sessions stop after a few hours.
- The developer's laptop has an NVIDIA RTX 5070 Ti with 12 GB of memory. A ResNet-34 U-Net on 256 × 256 chips with batch 16 fits easily.

The spec also leaves open the training settings, what a pixel without input means in training, how the 256-pixel chips meet the 320-pixel model input, how weights are stored and loaded safely, and where the registered model and its gate score live.

## Decision

**Where:** training runs on the local GPU. PyTorch comes from the PyTorch package index as a CUDA 13.4 build (`torch==2.16.0+cu134`), because that is the first index with builds for this GPU. `requirements-ml.txt` keeps plain `~=` ranges, and the install note names the index. Data and weights stay on the developer's machine until they go to Blob (T-2.6).

**BLAS:** the conda env uses OpenBLAS (`environment.yml`). With MKL, conda also installs `llvm-openmp`, whose `libiomp5md.dll` in `Library\bin` is found before PyTorch's own copy on Windows. It lacks a function PyTorch needs, so `import torch` fails with "The specified procedure could not be found". An env that already has MKL switches with `conda install -c conda-forge "libblas=*=*openblas"` and then `conda remove llvm-openmp`.

OpenBLAS reserves about 120 MB of memory per thread when numpy loads, with one thread per CPU core by default. With 24 cores that is about 2.9 GB in every process, and the chip export runs many processes. The `terrascan` package therefore sets `OPENBLAS_NUM_THREADS=4` unless the environment already sets it (`terrascan/__init__.py`).

**Training** (`terrascan/ml/train.py`)

- `segmentation_models_pytorch.Unet` with a `resnet34` encoder and ImageNet weights. smp adapts the first layer to 25 (optical) or 6 (radar) channels.
- Loss: cross-entropy with the class weights from `config/normalisation.json` and `ignore_index=0`, plus multiclass Dice over classes 1 and up, also ignoring 0. Dice weight 1.
- AdamW, learning rate 3e-4, weight decay 1e-4, a one-cycle schedule with 10% warm-up, batch 16, at most 40 epochs, bfloat16 autocast on the GPU.
- The epoch with the best validation mIoU (ADR 0020 scoring) is kept. Training stops after 8 epochs without a better one. Test tiles are never used to choose anything.
- Inputs are normalised with the training statistics. A missing value becomes 0, the mean. A pixel missing any input channel gets label Ignore in training, and no prediction when scored, as in ADR 0020.
- Augmentation: a random 90° rotation and flip, the same for inputs and labels. Optical: one brightness factor between 0.95 and 1.05 for all 20 bands, pre and post, so the indices do not change. Radar: one offset between −0.5 and +0.5 dB for the 4 backscatter channels, so the ratios do not change.

**Sweeps** (`terrascan/ml/sweep.py`): the optical sweep has at most 10 runs, the radar sweep 4. Each run changes one setting from the default (learning rate, Dice weight, weight decay, batch size), and one run repeats the default with another seed to show how much a score moves by chance. Runs already in MLflow are not repeated.

**Input size:** models train on 256 × 256 chips. The shipped model takes 320 × 320: the tile plus a 32-pixel halo on each side, cropped after prediction. The worker gives the real neighbouring pixels as the halo. A training chip has no neighbours, so its halo is mirrored when it is scored or exported.

**Weights and safety**

- Training saves only the `state_dict` (plain tensors), under `data/models/{kind}/{run id}/best.pt`. Its sha256 goes into the MLflow run.
- Weights are loaded with `torch.load(..., weights_only=True)`, and only after the sha256 matches the run.
- The ImageNet encoder weights are downloaded once by smp from its published source.

**Export** (`terrascan/ml/export.py`): ONNX opset 17 with a fixed (1, channels, 320, 320) input, written to `data/models/onnx/{version}.onnx` with a `.sha256` file. ONNX Runtime and PyTorch must give the same class on at least 99.9% of pixels over 20 test tiles, or the export fails. ONNX Runtime opens a model only after its sha256 matches (`terrascan/ml/onnx_model.py`).

**Registry and gate** (`terrascan/ml/gate.py`)

- `config/models.toml` records, per model, its version, the sha256 of its ONNX file and its mIoU on the regression set.
- The regression set is 50 tiles from validation fires, never test fires, taken in turn from each fire with a fixed seed: `config/regression_tiles.csv`.
- A candidate model fails if its regression mIoU is more than 0.01 below the registered one.
- The gate runs locally before a model is registered. The CI checks the registered models again ([ADR 0046](0046-model-check-in-the-ci.md)).

## Alternatives considered

- **Colab or Kaggle, as planned:** free GPUs. Rejected: re-uploading 14 GB per session and session time limits cost more time than they save, and the data would leave the machine.
- **A cloud GPU:** fast and reproducible. Rejected for now: it costs money, and the local GPU is enough for this data.
- **Train at 320 × 320 with real neighbours:** matches the shipped input exactly. Rejected for v1: the chips would need a new export with halos, about 5 more hours. A U-Net is fully convolutional, so the trained weights work at 320. The parity and regression checks use the same mirrored halo, so they are consistent.
- **Fill missing inputs and keep their labels:** more training pixels. Rejected: the model would learn to guess from filler values, and the scores would not match the ADR 0020 rule.
- **Save the whole model with `torch.save(model)`:** simpler to load. Rejected: loading it needs pickle, which spec §15 does not allow for untrusted files.

## Consequences

- The spec drops "Colab or Kaggle". Training needs a CUDA GPU with about 8 GB or more; on a CPU it still runs, very slowly.
- Every model can be traced from its ONNX file (sha256) to its MLflow run, weights, data hashes and git commit.
- Changing a training setting does not need a new ADR when it is found by a sweep and recorded in MLflow. Changing the architecture, inputs, classes or the scoring does.
