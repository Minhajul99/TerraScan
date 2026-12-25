"""Grad-CAM on the last decoder block (spec §7.7)."""

from typing import Any

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from terrascan.ml.gradcam import gradcam  # noqa: E402


class TinyModel(torch.nn.Module):  # type: ignore[misc]
    """The decoder copies its two input channels. The first speaks for class 1, the other for 2."""

    def __init__(self) -> None:
        super().__init__()
        self.decoder = torch.nn.Module()
        self.decoder.blocks = torch.nn.ModuleList([torch.nn.Identity()])
        self.head = torch.nn.Conv2d(2, 3, 1, bias=False)
        with torch.no_grad():
            self.head.weight[:] = torch.tensor([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]])[
                ..., None, None
            ]

    def forward(self, x: Any) -> Any:
        return self.head(self.decoder.blocks[-1](x))


def inputs() -> np.ndarray:
    values = np.zeros((2, 320, 320), np.float32)
    values[0, :, :160] = 1  # class 1 in the west
    values[1, :, 160:] = 2  # class 2 in the east, the strongest in one corner
    values[1, 32:64, 256:288] = 4
    return values


def test_heat_is_where_the_class_comes_from() -> None:
    heat = gradcam(TinyModel(), inputs(), 2, np.ones((256, 256), np.bool_))
    assert heat is not None
    assert heat.shape == (256, 256)
    assert (heat.min(), heat.max()) == (0, 1)
    assert not heat[:, :128].any()
    assert (heat[:32, 224:] == 1).all()
    assert heat[200, 200] == pytest.approx(0.5)


def test_a_class_that_is_not_there_has_no_heat() -> None:
    values = inputs()
    values[1] = 0
    assert gradcam(TinyModel(), values, 2, np.ones((256, 256), np.bool_)) is None


def test_pixels_without_images_do_not_count() -> None:
    usable = np.zeros((256, 256), np.bool_)
    assert gradcam(TinyModel(), inputs(), 2, usable) is None
    usable[:, :200] = True
    heat = gradcam(TinyModel(), inputs(), 2, usable)
    assert heat is not None
    assert not heat[:, 200:].any()


def test_the_real_architecture() -> None:
    pytest.importorskip("segmentation_models_pytorch")
    from terrascan.ml.models import build_model

    torch.manual_seed(1)
    model = build_model("optical", pretrained=False).eval()
    values = np.random.default_rng(1).normal(size=(25, 320, 320)).astype(np.float32)
    found = [gradcam(model, values, c, np.ones((256, 256), np.bool_)) for c in (1, 2, 3, 4)]
    assert any(h is not None and h.max() == 1 for h in found)
