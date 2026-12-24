"""The burned classes of a map as polygons (spec §8.2, ADR 0024)."""

import numpy as np
import shapely
from affine import Affine
from numpy.typing import NDArray
from pyproj import Transformer
from rasterio.features import shapes

BURNED = (2, 3, 4, 5)


def severity_polygons(
    classes: NDArray[np.uint8], transform: Affine, epsg: int
) -> list[tuple[int, bytes]]:
    """(class, WKB in longitude and latitude) of every connected patch of a burned class.

    Pixels that only touch at a corner are separate patches. Joining them would give shapes
    that cross themselves, which PostGIS cannot intersect.
    """
    found = [
        (int(value), shape)
        for shape, value in shapes(
            classes, mask=np.isin(classes, BURNED), connectivity=4, transform=transform
        )
    ]
    if not found:
        return []
    to_lonlat = Transformer.from_crs(epsg, 4326, always_xy=True)
    polygons = np.array(
        [shapely.Polygon(s["coordinates"][0], s["coordinates"][1:]) for _, s in found]
    )
    lonlat = shapely.transform(
        polygons, lambda xy: np.column_stack(to_lonlat.transform(xy[:, 0], xy[:, 1]))
    )
    return list(zip((value for value, _ in found), shapely.to_wkb(lonlat), strict=True))
