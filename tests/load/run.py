"""Load tests on this computer (spec §13, T-9.4).

    .venv-load/Scripts/python tests/load/run.py  # all scenarios
    .venv-load/Scripts/python tests/load/run.py Repeat Readers

Starts a second TerraScan with the current code (docker-compose.yml in this folder), runs one
scenario after the other against it, and removes it with its data. Ends with 1 when a target
was missed. It needs data/models (DVC) and data/raw/assets (terrascan.exposure.assets).
"""

# ruff: noqa: S603 - every command is fixed in this file

import argparse
import os
import secrets
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parents[1] / "data" / "raw" / "assets" / "osm"
COMPOSE = ["docker", "compose", "-f", str(HERE / "docker-compose.yml")]
SCENARIOS = {"Cold": 1, "Repeat": 1, "Queue": 12, "Readers": 20}  # and how many users


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("scenarios", nargs="*", choices=[*SCENARIOS, []], default=[])
    args = parser.parse_args()
    extracts = [path.name.split("-")[-1][:6] for path in ASSETS.glob("*.osm.pbf")]
    if not extracts:
        parser.error("no buildings and roads in data/raw/assets, see terrascan.exposure.assets")
    env = os.environ | {
        "LOAD_PASSWORD": secrets.token_hex(16),  # only lives as long as this run
        "LOAD_ASSETS": f"{datetime.strptime(max(extracts), '%y%m%d'):%Y-%m-%d}",
    }
    missed = []
    try:
        subprocess.run(
            [*COMPOSE, "up", "-d", "--build", "--wait", "api", "worker"], env=env, check=True
        )
        for name in args.scenarios or SCENARIOS:
            users = str(SCENARIOS[name])
            command = [
                sys.executable, "-m", "locust", "-f", str(HERE / "locustfile.py"), name,
                "--headless", "--only-summary", "--host", "http://127.0.0.1:8011/api/v1",
                "--users", users, "--spawn-rate", users, "--run-time", "40m",
                "--exit-code-on-error", "1",
            ]  # fmt: skip
            print(f"\n=== {name}", flush=True)
            if subprocess.run(command, env=env, check=False).returncode:
                missed.append(name)
    finally:
        subprocess.run([*COMPOSE, "down", "--volumes", "--timeout", "10"], env=env, check=False)
    print("\nmissed:", ", ".join(missed) or "none")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
