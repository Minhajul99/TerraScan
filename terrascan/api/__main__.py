"""python -m terrascan.api: the API on port 8000 with JSON logs."""

import os

import uvicorn

from terrascan.logs import setup_logging
from terrascan.telemetry import setup_telemetry


def main() -> None:
    setup_logging()
    setup_telemetry("terrascan-api")
    uvicorn.run(
        "terrascan.api.main:create_app",
        factory=True,
        # Only this machine, unless a container sets another address.
        host=os.environ.get("TERRASCAN_API_HOST", "127.0.0.1"),
        port=int(os.environ.get("TERRASCAN_API_PORT", "8000")),
        log_config=None,  # setup_logging did it
        server_header=False,
    )


if __name__ == "__main__":
    main()
