"""The two U-Nets (spec §7.3, §7.4) and prediction on chips."""

from typing import Literal

import numpy as np
import segmentation_models_pytorch as smp
import torch
from numpy.typing import NDArray

from terrascan.pipeline.features import OPTICAL_CHANNELS, RADAR_CHANNELS
from terrascan.pipeline.indices import IGNORE

Kind = Literal["optical", "radar"]
CLASSES = {"optical": 5, "radar": 3}  # Ignore is class 0 in both
CHANNELS = {"optical": len(OPTICAL_CHANNELS), "radar": len(RADAR_CHANNELS)}
ENCODER = "resnet34"
INPUT_PX = 320  # ONNX input with a 32 px halo (spec §4, §7.6)
VERSIONS = {"optical": "sev-r34-1.0.0", "radar": "sar-r34-1.0.0"}


def build_model(kind: Kind, pretrained: bool = True) -> torch.nn.Module:
    """U-Net with a ResNet-34 encoder. ImageNet weights only when training starts."""
    model: torch.nn.Module = smp.Unet(
        encoder_name=ENCODER,
        encoder_weights="imagenet" if pretrained else None,
        in_channels=CHANNELS[kind],
        classes=CLASSES[kind],
    )
    return model


def load_weights(model: torch.nn.Module, path: str) -> torch.nn.Module:
    """Load a state dict. weights_only=True: a weights file cannot run code (spec §15)."""
    state = torch.load(path, map_location="cpu", weights_only=True)
    model.load_state_dict(state)
    return model


def to_classes(logits: torch.Tensor) -> torch.Tensor:
    """Most likely class, never Ignore: (batch, classes, y, x) to (batch, y, x)."""
    return torch.argmax(logits[:, 1:], dim=1) + 1


def predict(
    model: torch.nn.Module, inputs: torch.Tensor, usable: NDArray[np.bool_] | None = None
) -> NDArray[np.uint8]:
    """Classes for one normalised (channels, y, x) input. No prediction where not usable."""
    device = next(model.parameters()).device
    model.eval()
    with torch.no_grad():
        logits = model(inputs[None].to(device))
    classes = np.asarray(to_classes(logits)[0].cpu().numpy(), dtype=np.uint8)
    if usable is not None:
        classes[~usable] = IGNORE
    return classes
