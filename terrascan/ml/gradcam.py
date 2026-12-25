"""Grad-CAM: which parts of a tile speak for a class (spec §7.7).

Seg-Grad-CAM on the last decoder block. The score is the sum of the class logits over the
pixels where the model chose that class.
"""

import numpy as np
import torch
from numpy.typing import NDArray

from terrascan.ml.models import to_classes
from terrascan.ml.onnx_model import HALO_PX, TILE_PX

CORE = slice(HALO_PX, HALO_PX + TILE_PX)


def gradcam(
    model: torch.nn.Module,
    inputs: NDArray[np.float32],
    class_id: int,
    usable: NDArray[np.bool_],
) -> NDArray[np.float32] | None:
    """Heat from 0 to 1 for the middle 256 x 256 of a normalised (channels, 320, 320) input.

    None when the model does not find the class in a usable pixel.
    """
    kept: list[torch.Tensor] = []
    block = model.decoder.blocks[-1]
    hook = block.register_forward_hook(lambda _module, _inputs, output: kept.append(output))
    try:
        # The gradient needs a graph, and the weights may be frozen.
        logits = model(torch.from_numpy(inputs)[None].requires_grad_())
    finally:
        hook.remove()
    chosen = to_classes(logits.detach())[0, CORE, CORE].numpy() == class_id
    chosen &= usable
    if not chosen.any():
        return None
    score = logits[0, class_id, CORE, CORE][torch.from_numpy(chosen)].sum()
    (gradient,) = torch.autograd.grad(score, kept[0])
    weights = gradient.mean(dim=(2, 3), keepdim=True)
    heat = torch.relu((weights * kept[0].detach()).sum(dim=1))[0, CORE, CORE].numpy()
    heat = np.where(usable, heat, 0)
    return np.asarray(heat / max(float(heat.max()), 1e-12), np.float32)
