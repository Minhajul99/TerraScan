"""The package layout from CLAUDE.md exists and every subpackage imports."""

import importlib

import pytest

SUBPACKAGES = [
    "grid",
    "pipeline",
    "labels",
    "ml",
    "exposure",
    "recovery",
    "api",
    "worker",
    "db",
]


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name: str) -> None:
    module = importlib.import_module(f"terrascan.{name}")
    assert module.__doc__, f"terrascan.{name} needs a docstring saying what it holds"
