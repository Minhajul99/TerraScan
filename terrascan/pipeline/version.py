"""Pipeline version, part of every cache key (spec §10.4).

Bump it whenever composite or preprocessing output changes.

0.2.0: the worker chooses the radar orbit from the catalogue footprints (ADR 0023).
"""

PIPELINE_VERSION = "0.2.0"
