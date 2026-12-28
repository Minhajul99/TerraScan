"""python -m terrascan.worker: process jobs until stopped (Ctrl+C or SIGTERM)."""

import signal
from types import FrameType

from terrascan.db.engine import create_db_engine
from terrascan.logs import setup_logging
from terrascan.telemetry import setup_telemetry
from terrascan.worker.loop import Worker, refuse_admin
from terrascan.worker.settings import WorkerSettings


def main() -> None:
    setup_logging()
    setup_telemetry("terrascan-worker")
    settings = WorkerSettings()  # type: ignore[call-arg]  # filled from the environment
    engine = create_db_engine(settings.sqlalchemy_url())
    refuse_admin(engine)
    worker = Worker(
        engine,
        settings.location,
        slots=settings.slots,
        tile_timeout_s=settings.tile_timeout_s,
        wake=settings.wake_queue(),
    )

    def stop(_signal: int, _frame: FrameType | None) -> None:
        worker.stop.set()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    worker.run()
    engine.dispose()


if __name__ == "__main__":
    main()
