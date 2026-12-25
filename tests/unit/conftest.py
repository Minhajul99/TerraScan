"""Unit tests give the same result on every machine, whatever is in the local .env."""

import os

import pytest

from terrascan.api.settings import ApiSettings
from terrascan.worker.settings import WorkerSettings


@pytest.fixture(autouse=True)
def no_local_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for settings in (ApiSettings, WorkerSettings):
        monkeypatch.setitem(settings.model_config, "env_file", None)
    # The integration tests load .env into the environment of the whole run.
    for name in list(os.environ):
        if name in ("ENV", "AUTH_DISABLED") or name.startswith("TERRASCAN_"):
            monkeypatch.delenv(name)
