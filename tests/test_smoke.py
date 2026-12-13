"""Smoke test: the package imports and the toolchain runs."""

import terrascan


def test_package_imports() -> None:
    assert terrascan.__version__ == "0.1.0"
