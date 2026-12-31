"""U-Nets, loss, ONNX export and parity, gates G3 and G4, sweep rules (T-4.2 to T-4.6).

Skipped without torch (CI). Models are built without downloading weights.
"""

from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("segmentation_models_pytorch")

from terrascan.ml import evaluate, models, sweep  # noqa: E402
from terrascan.ml.export import export_onnx, parity  # noqa: E402
from terrascan.ml.onnx_model import ModelHashError, OnnxModel, pad_tile  # noqa: E402
from terrascan.ml.train import TrainConfig, make_loss, milder, parse  # noqa: E402


@pytest.fixture(scope="module")
def radar_model() -> torch.nn.Module:
    torch.manual_seed(0)
    return models.build_model("radar", pretrained=False).eval()


def test_shapes_and_classes(radar_model: torch.nn.Module) -> None:
    with torch.no_grad():
        logits = radar_model(torch.zeros(1, 6, 320, 320))
    assert logits.shape == (1, 3, 320, 320)
    classes = models.to_classes(logits)
    assert classes.min() >= 1  # never Ignore
    predicted = models.predict(radar_model, torch.zeros(6, 64, 64), np.zeros((64, 64), bool))
    assert (predicted == 0).all()


def test_weights_round_trip_safely(radar_model: torch.nn.Module, tmp_path: Path) -> None:
    path = tmp_path / "w.pt"
    torch.save(radar_model.state_dict(), path)
    again = models.load_weights(models.build_model("radar", pretrained=False), str(path))
    first = next(iter(radar_model.state_dict().values()))
    assert torch.equal(next(iter(again.state_dict().values())), first)
    torch.save({"code": print}, tmp_path / "bad.pt")  # not plain tensors
    with pytest.raises(Exception, match=r"(?i)weights_only|unsupported|global"):
        models.load_weights(models.build_model("radar", pretrained=False), str(tmp_path / "bad.pt"))


def test_loss_ignores_class_zero() -> None:
    loss = make_loss([0.0, 1.0, 2.0], 3, 1.0, torch.device("cpu"))
    logits = torch.randn(2, 3, 8, 8)
    labels = torch.randint(1, 3, (2, 8, 8))
    masked = labels.clone()
    masked[:, :4] = 0
    other = logits.clone()
    other[:, :, :4] = 50.0  # wild logits where the labels are Ignore
    assert torch.isclose(loss(logits, masked), loss(other, masked), atol=1e-5)
    assert not torch.isclose(loss(logits, labels), loss(other, labels))


def test_onnx_export_parity_and_hash(radar_model: torch.nn.Module, tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    digest = export_onnx(radar_model, "radar", path)
    assert (tmp_path / "m.onnx.sha256").read_text().startswith(digest)
    onnx_model = OnnxModel(path, digest)
    rng = np.random.default_rng(0)
    tiles = [rng.normal(size=(6, 256, 256)).astype(np.float32) for _ in range(2)]
    assert parity(radar_model, onnx_model, tiles) >= 0.999
    usable = np.ones((256, 256), bool)
    usable[0, 0] = False
    classes = onnx_model.predict_tile(tiles[0], usable)
    assert classes.shape == (256, 256)
    assert classes[0, 0] == 0
    with pytest.raises(ModelHashError):
        OnnxModel(path, "0" * 64)


def test_pad_tile_mirrors() -> None:
    tile = np.arange(256 * 256, dtype=np.float32).reshape(1, 256, 256)
    padded = pad_tile(tile)
    assert padded.shape == (1, 320, 320)
    assert (padded[:, 32:288, 32:288] == tile).all()
    assert padded[0, 31, 32] == tile[0, 1, 0]


def test_g3_and_g4() -> None:
    scores = {
        "optical-unet": 0.6,
        "dnbr-thresholds": 0.4,
        "random-forest": 0.55,
        "radar-unet": 0.7,
        "radar-threshold": 0.7,
    }
    assert evaluate.gates(scores) == {"G3": True, "G4": False}


def test_sweep_changes_one_setting_at_a_time() -> None:
    default = sweep.config_key(TrainConfig("optical", epochs=5))
    configs = sweep.sweep_configs("optical", epochs=5)
    assert len(configs) <= sweep.MAX_RUNS
    for config in configs[1:]:
        changed = [k for k, v in sweep.config_key(config).items() if v != default[k]]
        assert len(changed) == 1


def test_train_arguments() -> None:
    config = parse(["radar", "--epochs", "3", "--learning-rate", "0.001", "--max-train-tiles", "5"])
    assert config == TrainConfig("radar", epochs=3, learning_rate=0.001, max_train_tiles=5)


def test_milder_class_weights_keep_their_order() -> None:
    weights = [0.0, 0.25, 4.0]
    assert milder(weights, 1.0) == weights
    assert milder(weights, 0.5) == [0.0, 0.5, 2.0]
    assert milder(weights, 0.0) == [0.0, 1.0, 1.0]  # no class weights, and Ignore still counts 0


def test_a_run_from_before_a_setting_existed_counts_as_its_default() -> None:
    config = TrainConfig("optical", epochs=5)
    old = sweep.config_key(config)
    del old["class_weight_power"]
    assert sweep.is_run_of(old, config)
    assert not sweep.is_run_of(old, TrainConfig("optical", epochs=5, class_weight_power=0.5))
    assert not sweep.is_run_of(old, TrainConfig("optical", epochs=6))
