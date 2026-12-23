"""Regression set and CI model gate (T-4.8). Needs no torch."""

from pathlib import Path

from terrascan.ml import gate


def test_regression_set_spreads_over_fires() -> None:
    validation = {f"f{n}": [f"t{n}-{k}" for k in range(30)] for n in range(4)}
    chosen = gate.choose_regression(validation, count=10)
    assert len(chosen) == 10
    per_fire = [sum(f == fire for f, _ in chosen) for fire in validation]
    assert max(per_fire) - min(per_fire) <= 1
    assert chosen == gate.choose_regression(validation, count=10)
    assert len(gate.choose_regression({"a": ["x"]}, count=50)) == 1


def test_gate_and_registry(tmp_path: Path) -> None:
    assert gate.gate_passes(0.60, 0.59)
    assert not gate.gate_passes(0.60, 0.5899)
    entries = {
        "optical": {"version": "sev-r34-1.0.0", "onnx_sha256": "ab", "regression_mIoU": 0.61}
    }
    gate.write_registry(tmp_path / "m.toml", entries)
    assert gate.read_registry(tmp_path / "m.toml") == entries
    assert gate.read_registry(tmp_path / "none.toml") == {}
