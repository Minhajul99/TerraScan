# ADR 0008: Serve models with ONNX Runtime on CPU

- Status: Accepted. The batch size is fixed at 1 ([ADR 0021](0021-model-training.md)), and training moved to a local GPU.
- Date: 2026-12-15
- Spec: §7.6 (export and serving), §7.7 (explainability), §15.4 (model files)

## Context

Models are trained in PyTorch on free Colab or Kaggle GPUs. In production, workers run inference on 320 × 320 px tiles at 10 m. A 500 km² job is at most 120 tiles. GPUs in Azure cost money even when idle, and Container Apps' scale-to-zero (ADR 0007) is simplest on CPU.

PyTorch is a large dependency (gigabytes with CUDA), and loading untrusted PyTorch files can run arbitrary code.

## Decision

Export trained models to **ONNX** and run them with **ONNX Runtime on CPU** in the workers.

- ONNX opset ≥ 17, fixed 320 × 320 input, dynamic batch.
- **Parity check:** on 20 test tiles, ONNX and PyTorch argmax must agree on ≥ 99.9% of pixels.
- Model files are verified against their sha256 in `model_versions` before loading.
- Workers load one pinned version per model. Every result records the versions.
- **Exception:** Grad-CAM needs gradients, so it runs on demand in a separate `explain` worker with CPU PyTorch, using `torch.load(weights_only=True)`.

## Alternatives considered

- **PyTorch in the workers:** no export step. Rejected: much larger images, slower cold starts and a bigger attack surface.
- **GPU inference:** faster per tile. Rejected: cost when idle, and per-tile time is dominated by image download and compositing, not the model.
- **A managed endpoint (Azure ML):** built-in scaling. Rejected: another service, plus cost and setup, for a small model.

## Consequences

- Small, fast worker images with no GPU and no CUDA.
- An export step and a parity test in the training pipeline (T-4.6). A model that fails parity cannot be deployed.
- The explain worker is the only place with PyTorch.
- Revisit if model inference (not image loading) becomes the bottleneck in the M1 timing (T-1.7).
