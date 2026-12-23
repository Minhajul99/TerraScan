"""Model input channels (spec §5.3, §7.3).

Training chips store the composites. These functions turn them into model channels, and the
worker uses the same functions, so training and inference cannot drift apart.
"""

import numpy as np

from terrascan.pipeline.indices import FloatArray, dnbr, nbr, ndvi
from terrascan.pipeline.s2 import BANDS

POLARISATIONS = ("vv", "vh")

OPTICAL_CHANNELS = (
    *(f"{band}_pre" for band in BANDS),
    *(f"{band}_post" for band in BANDS),
    "NDVI_pre",
    "NDVI_post",
    "NBR_pre",
    "NBR_post",
    "dNBR",
)
RADAR_CHANNELS = (
    *(f"{p.upper()}_pre" for p in POLARISATIONS),
    *(f"{p.upper()}_post" for p in POLARISATIONS),
    *(f"{p.upper()}_ratio" for p in POLARISATIONS),
)


def optical_features(pre: FloatArray, post: FloatArray) -> FloatArray:
    """The 25 optical channels from pre and post reflectance, each (10, y, x) in BANDS order.

    NaN where a composite has no data.
    """
    if pre.shape[0] != len(BANDS) or post.shape != pre.shape:
        raise ValueError(f"expected two ({len(BANDS)}, y, x) arrays, got {pre.shape}, {post.shape}")
    b08, b04, b12 = (BANDS.index(b) for b in ("B08", "B04", "B12"))
    nbr_pre, nbr_post = nbr(pre[b08], pre[b12]), nbr(post[b08], post[b12])
    indices = [
        ndvi(pre[b08], pre[b04]),
        ndvi(post[b08], post[b04]),
        nbr_pre,
        nbr_post,
        dnbr(nbr_pre, nbr_post),
    ]
    return np.concatenate([pre, post, np.stack(indices)]).astype(np.float32)


def radar_features(pre_db: FloatArray, post_db: FloatArray) -> FloatArray:
    """The 6 radar channels from pre and post gamma0 in dB, each (2, y, x) as VV, VH.

    NaN where a composite has no data.
    """
    if pre_db.shape[0] != len(POLARISATIONS) or post_db.shape != pre_db.shape:
        raise ValueError(f"expected two (2, y, x) arrays, got {pre_db.shape}, {post_db.shape}")
    return np.concatenate([pre_db, post_db, post_db - pre_db]).astype(np.float32)
