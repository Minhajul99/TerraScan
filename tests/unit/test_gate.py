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


def entry(name: str, score: float, **more: str) -> dict[str, str | float]:
    return {"version": name, "onnx_sha256": f"sha of {name}", "regression_mIoU": score} | more


def test_the_replaced_model_is_found_behind_later_edits_of_the_file() -> None:
    new, old = entry("b", 0.55), entry("a", 0.60)
    # newest first: the new model, the same one with another field, the one before it
    assert gate.replaced(new, [new, entry("b", 0.55, mlflow_run_id="x"), old]) == old
    assert gate.replaced(old, [old]) is None


def test_a_registered_model_needs_its_own_score_and_no_drop() -> None:
    assert gate.problem(entry("a", 0.60), None, 0.6002) is None
    assert gate.problem(entry("b", 0.595), entry("a", 0.60), 0.595) is None
    assert "but config/models.toml says 0.6000" in str(gate.problem(entry("a", 0.60), None, 0.55))
    assert "below a" in str(gate.problem(entry("b", 0.58), entry("a", 0.60), 0.58))
    assert gate.problem(entry("a", 0.60), None, float("nan")) is not None
