"""M1 data spike: smoke-suspect mask on the Kingston scenes (T-1.4, spec Q4).

    python notebooks/m1_smoke.py

Uses single scenes at 20 m: scenes taken while the fire burned, and later clear scenes as the
control, where anything flagged is a false alarm. Run m1_review.py first.
Spike code: nothing may import this file.
"""

import json
from datetime import date

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
from m1_review import FIRES, MAPS, NBAC, WORK, grid, mask_of, true_colour

from terrascan.pipeline import s2
from terrascan.pipeline.indices import nbr, normalised_difference
from terrascan.pipeline.source import PlanetaryComputerSource

DATES = (date(2025, 8, 3), date(2025, 9, 22))
B02_LIMITS = (0.08, 0.10, 0.12, 0.15, 0.20, 0.25)
NBR_LIMITS = (-0.3, 0.0, 9.0)  # 9.0 switches the NBR condition off


def main():
    record = gpd.read_file(f"zip://{NBAC}").query("GID == @FIRES[0].gid").to_crs(32622)
    geobox = grid(record.geometry.iloc[0], 32622, resolution=20)
    inside = mask_of(record.geometry.iloc[0], geobox)
    stack = PlanetaryComputerSource().load_s2(geobox, *DATES)
    clear = s2.clear_mask(stack)
    table, views = [], []
    for n, when in enumerate(stack.times):
        refl = {b: np.clip(v[n].astype("float32") - stack.offsets[n], 0, None) * 1e-4 for b, v in stack.bands.items()}
        has_data = stack.bands["B02"][n] > 0
        if has_data.mean() < 0.5:
            continue
        land = clear[n] & (normalised_difference(refl["B03"], refl["B08"]) < 0)
        ratio = nbr(refl["B08"], refl["B12"])
        row = {"date": when.isoformat()[:10], "clear_pct_fire": round(100 * float(clear[n][inside].mean()), 1)}
        seen = clear[n]
        if seen.mean() > 0.05:
            row["b02_p50_p90_p99_clear"] = [round(float(v), 3) for v in np.percentile(refl["B02"][seen], [50, 90, 99])]
            row["flagged_pct_of_clear"] = {
                f"B02>{b} NBR<{r}": round(100 * float(((refl["B02"] > b) & (ratio < r))[seen].mean()), 2)
                for b in B02_LIMITS for r in NBR_LIMITS
            }
            row["clear_land_pct"] = round(100 * float(land.mean()), 1)
        table.append(row)
        views.append((row["date"], refl, clear[n]))
        print({k: v for k, v in row.items() if k != "flagged_pct_of_clear"}, flush=True)
        print("    ", row.get("flagged_pct_of_clear"), flush=True)
    (WORK / "smoke.json").write_text(json.dumps(table, indent=2), encoding="utf-8")

    chosen = [v for v in views if v[2].mean() > 0.05][:8]
    fig, axes = plt.subplots(3, len(chosen), figsize=(3.2 * len(chosen), 9.6), squeeze=False)
    for column, (title, refl, seen) in enumerate(chosen):
        s = slice(None, None, 2)
        images = (
            (title, true_colour(*(refl[b][s, s] for b in ("B04", "B03", "B02"))), {}),
            ("B12, B8A, B04", np.clip(np.stack([refl[b][s, s] for b in ("B12", "B8A", "B04")], -1) / 0.4, 0, 1), {}),
            ("B02 where SCL says clear", np.where(seen, refl["B02"], np.nan)[s, s], {"cmap": "magma", "vmin": 0, "vmax": 0.25}),
        )
        for ax, (name, image, style) in zip(axes[:, column], images, strict=True):
            ax.imshow(image, interpolation="nearest", **style)
            ax.set_title(name, fontsize=10)
            ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(MAPS / "kingston_smoke_scenes.jpg", dpi=90, pil_kwargs={"quality": 85})


if __name__ == "__main__":
    main()
