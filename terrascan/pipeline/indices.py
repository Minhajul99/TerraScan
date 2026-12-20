"""Spectral indices and dNBR severity classes (spec §5.4, ADR 0011)."""

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float32]

EPSILON = 1e-6

# Class IDs of ADR 0011.
IGNORE = 0
UNBURNED = 1
LOW = 2
MODERATE = 3
HIGH = 4

# Lower edges of Low, Moderate and High. dNBR is unscaled (not x1000).
DNBR_EDGES = (0.10, 0.27, 0.66)


def normalised_difference(a: FloatArray, b: FloatArray) -> FloatArray:
    """(a - b) / (a + b). NaN stays NaN."""
    return np.asarray((a - b) / (a + b + EPSILON), dtype=np.float32)


def ndvi(nir: FloatArray, red: FloatArray) -> FloatArray:
    """NDVI from B08 and B04 reflectance."""
    return normalised_difference(nir, red)


def nbr(nir: FloatArray, swir2: FloatArray) -> FloatArray:
    """NBR from B08 and B12 reflectance."""
    return normalised_difference(nir, swir2)


def dnbr(nbr_pre: FloatArray, nbr_post: FloatArray) -> FloatArray:
    """Drop in NBR. Positive means vegetation loss."""
    return np.asarray(nbr_pre - nbr_post, dtype=np.float32)


def severity_class(dnbr_values: FloatArray) -> NDArray[np.uint8]:
    """Severity class per pixel. NaN becomes IGNORE.

    Each class includes its lower edge and excludes its upper edge.
    """
    edges = np.asarray(DNBR_EDGES, dtype=np.float32)
    classes = (np.digitize(dnbr_values, edges) + UNBURNED).astype(np.uint8)
    classes[np.isnan(dnbr_values)] = IGNORE
    return classes
