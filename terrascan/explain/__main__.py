"""python -m terrascan.explain: the explain service on port 8001. Never make it public."""

import os

import uvicorn

from terrascan.logs import setup_logging


def main() -> None:
    setup_logging()
    uvicorn.run(
        "terrascan.explain.app:create_app",
        factory=True,
        host=os.environ.get("TERRASCAN_EXPLAIN_HOST", "127.0.0.1"),
        port=8001,
        log_config=None,  # setup_logging did it
        server_header=False,
    )


if __name__ == "__main__":
    main()
