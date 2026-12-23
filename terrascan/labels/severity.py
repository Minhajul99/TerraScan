"""Training labels from the extended assessment (spec §6.3, ADR 0011, ADR 0018).

Optical labels are the severity classes of ADR 0011. Radar labels only separate burned from
unburned. In both, 0 is Ignore: left out of the loss and out of every metric.
"""

from dataclasses import dataclass
from datetime import date

import numpy as np
from numpy.typing import NDArray
from odc.geo.geobox import GeoBox
from rasterio.features import geometry_mask  # type: ignore[import-untyped]
from shapely.geometry.base import BaseGeometry

from terrascan.pipeline import s2
from terrascan.pipeline.indices import (
    DNBR_EDGES,
    IGNORE,
    UNBURNED,
    FloatArray,
    dnbr,
    severity_class,
)
from terrascan.pipeline.source import ImageSource
from terrascan.pipeline.windows import Window

Mask = NDArray[np.bool_]
Labels = NDArray[np.uint8]

# Bump on any change to the rules or thresholds. Labels of different versions never mix.
LABEL_VERSION = 1

RING_M = 2000.0
WORLDCOVER_NO_DATA = 0
WORLDCOVER_WATER = 80
RADAR_BURNED = 2

# A pixel that looks smoky in this many views or more is bright ground, such as bare rock
# after a severe burn, and not smoke, which comes and goes (ADR 0018).
SMOKE_MIN_VIEWS_FOR_GROUND = 3

# Bands a label composite needs: B08 and B12 for NBR, B02 for the smoke test.
LABEL_BANDS = ("B02", "B08", "B12")

# Ground that had already burned before the pre window (ADR 0018).
EARLIER_BURN_DNBR = 0.27
EARLIER_BURN_BOX_PX = 5
EARLIER_BURNS: dict[str, Window] = {
    # NBAC merges the May 2025 Adam's Cove fire into the Kingston record. Summer 2024 is
    # before both fires.
    "2025_684": Window(date(2024, 6, 15), date(2024, 9, 15)),
}


@dataclass(frozen=True)
class FireLabels:
    optical: Labels  # (y, x), classes of ADR 0011
    radar: Labels  # (y, x), 0 ignore, 1 unburned, 2 burned
    version: int = LABEL_VERSION


def label_nbr(view: s2.S2Composite) -> FloatArray:
    """NBR, NaN where there is no data, or only smoky views and fewer than 3 of them."""
    values = view.nbr()
    values[view.smoke_suspect & (view.obs_count < SMOKE_MIN_VIEWS_FOR_GROUND)] = np.nan
    return values


def box_sum(values: NDArray[np.float64], size: int) -> NDArray[np.float64]:
    """Sum over a size x size box around each pixel. Beyond the edge counts as 0."""
    pad = size // 2
    total = np.pad(np.pad(values, pad).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    return np.asarray(
        total[size:, size:] - total[:-size, size:] - total[size:, :-size] + total[:-size, :-size]
    )


def box_mean(values: FloatArray, size: int) -> FloatArray:
    """Mean over a size x size box. NaN is skipped, and stays NaN in the result."""
    ok = np.isfinite(values)
    sums = box_sum(np.where(ok, values, 0.0).astype(np.float64), size)
    counts = box_sum(ok.astype(np.float64), size)
    return np.where(ok, sums / np.maximum(counts, 1.0), np.nan).astype(np.float32)


def earlier_burn(nbr_reference: FloatArray, nbr_pre: FloatArray, water: Mask) -> Mask:
    """Ground that burned between the reference window and the pre window.

    Water is left out first: its NBR changes a lot between years, and the box mean would
    spread that onto the shore. The box mean removes single noisy pixels but also shrinks a
    patch at its edges, so the patches found are grown back by half a box. Unknown where the
    reference has no data, which counts as burned to be safe.
    """
    change = dnbr(nbr_reference, nbr_pre)
    change[water] = np.nan
    change = box_mean(change, EARLIER_BURN_BOX_PX)
    with np.errstate(invalid="ignore"):
        found = (change >= EARLIER_BURN_DNBR).astype(np.float64)
    grown = box_sum(found, EARLIER_BURN_BOX_PX) > 0
    return np.asarray(np.isnan(nbr_reference) | grown, dtype=np.bool_)


def perimeter_masks(
    perimeter: BaseGeometry, geobox: GeoBox, ring_m: float = RING_M
) -> tuple[Mask, Mask]:
    """Pixels inside the perimeter, and pixels in the ring around it, by pixel centre.

    perimeter is in the CRS of the grid.
    """

    def cover(shape: BaseGeometry) -> Mask:
        if shape.is_empty:
            return np.zeros(geobox.shape, np.bool_)
        return np.asarray(~geometry_mask([shape], geobox.shape, geobox.affine), dtype=np.bool_)

    inside = cover(perimeter)
    return inside, cover(perimeter.buffer(ring_m)) & ~inside


def optical_labels(extended_dnbr: FloatArray, inside: Mask, ring: Mask, ignore: Mask) -> Labels:
    """The rules of spec §6.3, in their order.

    extended_dnbr is NaN where a composite has no data or only smoke. ignore holds the
    other pixels of rule 1: water, no land cover data and earlier burns.
    """
    labels = np.full(extended_dnbr.shape, IGNORE, np.uint8)
    labels[inside] = severity_class(extended_dnbr)[inside]
    with np.errstate(invalid="ignore"):
        labels[ring & (extended_dnbr < DNBR_EDGES[0])] = UNBURNED
    labels[ignore | np.isnan(extended_dnbr)] = IGNORE
    return labels


def radar_labels(optical: Labels) -> Labels:
    """Unburned stays unburned, every burned class becomes burned, Ignore stays Ignore."""
    radar = np.full(optical.shape, IGNORE, np.uint8)
    radar[optical == UNBURNED] = UNBURNED
    radar[optical > UNBURNED] = RADAR_BURNED
    return radar


def land_cover_ignore(land_cover: NDArray[np.uint8]) -> Mask:
    """Water, and pixels without land cover data (ADR 0018)."""
    return np.isin(land_cover, (WORLDCOVER_NO_DATA, WORLDCOVER_WATER))


def check_label_windows(post: Window, extended: Window) -> None:
    """Labels must never use an image of the model's post window (ADR 0011)."""
    if extended.start <= post.end:
        raise ValueError(f"extended window {extended} overlaps the post window {post}")


def labels_from_composites(
    pre: s2.S2Composite,
    extended: s2.S2Composite,
    land_cover: NDArray[np.uint8],
    perimeter: BaseGeometry,
    geobox: GeoBox,
    earlier: s2.S2Composite | None = None,
) -> FireLabels:
    """Labels of one fire on one pixel grid, from composites already made.

    perimeter is in the CRS of the grid. earlier is the composite of the EARLIER_BURNS
    window, if the fire has one.
    """
    nbr_pre = label_nbr(pre)
    extended_dnbr = dnbr(nbr_pre, label_nbr(extended))
    ignore = land_cover_ignore(land_cover)
    if earlier is not None:
        ignore |= earlier_burn(label_nbr(earlier), nbr_pre, ignore)
    inside, ring = perimeter_masks(perimeter, geobox)
    optical = optical_labels(extended_dnbr, inside, ring, ignore)
    return FireLabels(optical, radar_labels(optical))


def build_labels(
    source: ImageSource,
    geobox: GeoBox,
    perimeter: BaseGeometry,
    pre: Window,
    post: Window,
    extended: Window,
    earlier: Window | None = None,
) -> FireLabels:
    """Labels of one fire on one pixel grid, loading the composites.

    source must load LABEL_BANDS. perimeter is in the CRS of the grid. post is the initial
    post window: it is only used to check that no label comes from the model's images.
    earlier is the reference window of EARLIER_BURNS, if the fire has one.
    """
    check_label_windows(post, extended)

    def view(window: Window) -> s2.S2Composite:
        return s2.composite(source.load_s2(geobox, window.start, window.end))

    return labels_from_composites(
        view(pre),
        view(extended),
        source.load_worldcover(geobox),
        perimeter,
        geobox,
        None if earlier is None else view(earlier),
    )
