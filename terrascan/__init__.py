"""TerraScan: rapid post-wildfire damage and recovery mapping."""

import os

# OpenBLAS reserves about 120 MB per thread when numpy loads, one thread per CPU core by
# default. Our parallel jobs run many processes, so that adds up to gigabytes each (ADR 0021).
# This must run before numpy is imported. A value set in the environment wins.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")

# The onnxruntime package reports usage to Microsoft unless this is set before it is imported.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

__version__ = "0.1.0"
