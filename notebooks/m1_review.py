"""M1 data spike: numbers and maps for docs/reviews/M1.md (T-1.2 to T-1.6).

    python notebooks/m1_review.py            # all fires
    python notebooks/m1_review.py kingston   # one fire

Needs data/raw/nbac_2025/NBAC_2025_20260513.zip (see the T-1.1 notebook).
Writes maps to docs/reviews/m1/ and everything else to data/interim/m1/.
Spike code: nothing may import this file.
"""

import json
import math
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import ListedColormap
from odc.geo.geobox import GeoBox
from rasterio.features import geometry_mask
from scipy.ndimage import uniform_filter
from sklearn.metrics import roc_auc_score

from terrascan.grid.tiling import TILE_SIZE_M, utm_epsg
from terrascan.pipeline import s1, s2
from terrascan.pipeline.indices import DNBR_EDGES, dnbr, nbr, normalised_difference, severity_class
from terrascan.pipeline.source import PlanetaryComputerSource

ROOT = Path(__file__).resolve().parents[1]
NBAC = ROOT / "data/raw/nbac_2025/NBAC_2025_20260513.zip"
MAPS = ROOT / "docs/reviews/m1"
WORK = ROOT / "data/interim/m1"
CLASS_NAMES = ["Unburned", "Low", "Moderate", "High"]
CLASS_COLOURS = ListedColormap(["#ffffff", "#2f7d32", "#f6e04b", "#f28c28", "#b71c1c"])


@dataclass(frozen=True)
class Fire:
    name: str
    gid: str
    start: date
    end: date

    @property
    def windows(self) -> dict[str, tuple[date, date]]:
        return {
            "pre": (self.start - timedelta(45), self.start - timedelta(1)),
            "post": (self.end, self.end + timedelta(30)),
            "extended": (date(self.start.year + 1, 6, 15), date(self.start.year + 1, 9, 15)),
        }


FIRES = [
    # NBAC starts this record in May (an earlier fire), so the start date is from news reports.
    Fire("kingston", "2025_684", date(2025, 8, 3), date(2025, 8, 25)),
    Fire("central_nl", "2025_682", date(2025, 8, 5), date(2025, 8, 14)),
    Fire("saskatchewan", "2025_316", date(2025, 7, 18), date(2025, 8, 11)),
]


def true_colour(red, green, blue):
    rgb = np.stack([red, green, blue], axis=-1)
    return np.nan_to_num(np.clip(rgb / 0.2, 0, 1) ** (1 / 1.4))


def grid(perimeter, epsg, resolution=10):
    left, bottom, right, top = perimeter.buffer(2000).bounds
    snap = TILE_SIZE_M
    box = (
        math.floor(left / snap) * snap,
        math.floor(bottom / snap) * snap,
        math.ceil(right / snap) * snap,
        math.ceil(top / snap) * snap,
    )
    return GeoBox.from_bbox(box, crs=f"EPSG:{epsg}", resolution=resolution)


def mask_of(geometry, geobox):
    return geometry_mask([geometry], out_shape=geobox.shape, transform=geobox.affine, invert=True)


def smooth(values, size=5):
    """Moving mean that ignores NaN. uniform_filter alone would spread NaN along the rows."""
    ok = np.isfinite(values)
    total = uniform_filter(np.where(ok, values, 0).astype("float64"), size)
    share = uniform_filter(ok.astype("float64"), size)
    return np.where(ok, total / np.maximum(share, 1e-9), np.nan)


def pct(mask, where):
    return round(100 * float(mask[where].mean()), 1) if where.any() else None


def save_map(path, panels, outline, geobox, columns=3):
    box = geobox.extent.boundingbox
    extent = (box.left, box.right, box.bottom, box.top)
    rows = math.ceil(len(panels) / columns)
    shape = geobox.shape[0] / geobox.shape[1]
    fig, axes = plt.subplots(rows, columns, figsize=(4.6 * columns, (4.6 * shape + 0.5) * rows), squeeze=False)
    for ax in axes.flat:
        ax.set_axis_off()
    for ax, (title, image, style) in zip(axes.flat, panels, strict=False):
        step = max(1, max(image.shape[:2]) // 1000)
        shown = ax.imshow(image[::step, ::step], extent=extent, interpolation="nearest", **style)
        outline.boundary.plot(ax=ax, color="black" if style else "red", linewidth=0.6)
        ax.set_title(title, fontsize=10)
        if style and "vmin" in style and not isinstance(style["cmap"], ListedColormap):
            fig.colorbar(shown, ax=ax, shrink=0.7)
    if any(isinstance(style.get("cmap"), ListedColormap) for _, _, style in panels):
        handles = [plt.Rectangle((0, 0), 1, 1, color=CLASS_COLOURS(n + 1)) for n in range(4)]
        fig.legend(handles, CLASS_NAMES, ncols=4, loc="lower center", frameon=False)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(path, dpi=110, pil_kwargs={"quality": 85})
    plt.close(fig)


CLASS_STYLE = {"cmap": CLASS_COLOURS, "vmin": 0, "vmax": 4}
DNBR_STYLE = {"cmap": "RdYlGn_r", "vmin": -0.3, "vmax": 1.0}
RATIO_STYLE = {"cmap": "RdBu", "vmin": -5, "vmax": 5}


def optical(fire, source, geobox, inside, ring, outline, out):
    composites = {}
    out["s2"] = {}
    windows = dict(fire.windows)
    if fire.name == "kingston":  # same dates one year earlier, to find the May 2025 burn
        a, b = windows["pre"]
        windows["pre_2024"] = (a.replace(year=2024), b.replace(year=2024))
    for name, (a, b) in windows.items():
        stack = source.load_s2(geobox, a, b)
        composites[name] = c = s2.composite(stack)
        views = c.obs_count[inside]
        out["s2"][name] = {
            "window": f"{a}/{b}",
            "scenes": len(stack.times),
            "median_views": float(np.median(views)),
            "pct_0_views": round(100 * float((views == 0).mean()), 2),
            "pct_1_2_views": round(100 * float(((views > 0) & (views < 3)).mean()), 2),
            "pct_smoke_suspect": pct(c.smoke_suspect, inside),
            "newest": str(c.newest),
        }
        rgb = true_colour(*(c.reflectance(band) for band in ("B04", "B03", "B02")))
        plt.imsave(WORK / f"{fire.name}_{name}_true_colour.png", rgb)
        del stack
        print(fire.name, name, out["s2"][name], flush=True)

    pre = composites["pre"]
    water = normalised_difference(pre.reflectance("B03"), pre.reflectance("B08")) > 0
    change = {w: dnbr(pre.nbr(), composites[w].nbr()) for w in ("post", "extended")}
    both = np.isfinite(change["post"]) & np.isfinite(change["extended"]) & ~water
    land_in, land_ring = inside & both, ring & both
    out["water_pct_inside"] = pct(water, inside)
    out["dnbr"] = {}
    for name, values in change.items():
        classes = severity_class(values)
        out["dnbr"][name] = {
            "median_inside": round(float(np.median(values[land_in])), 3),
            "median_ring": round(float(np.median(values[land_ring])), 3),
            "pct_inside_burned": pct(values >= DNBR_EDGES[0], land_in),
            "pct_ring_burned": pct(values >= DNBR_EDGES[0], land_ring),
            "pct_ring_0.27": pct(values >= DNBR_EDGES[1], land_ring),
            "class_ha_inside": {
                n: round(float((classes[land_in] == k + 1).sum()) / 100) for k, n in enumerate(CLASS_NAMES)
            },
        }
    first, later = (severity_class(change[w])[land_in] for w in ("post", "extended"))
    out["class_matrix_pct"] = [
        [round(100 * float(((first == i) & (later == j)).mean()), 1) for j in range(1, 5)] for i in range(1, 5)
    ]
    if "pre_2024" in composites:
        earlier = dnbr(composites["pre_2024"].nbr(), pre.nbr())
        burned = (smooth(earlier) >= 0.27) & ~water
        out["may_fire"] = {
            "ha_inside_perimeter": round(float((burned & inside).sum()) / 100),
            "median_extended_dnbr_there": round(float(np.nanmedian(change["extended"][burned & land_in])), 3),
        }
        np.save(WORK / "may_2025_dnbr.npy", earlier)
        save_map(MAPS / "kingston_may_fire.jpg",
                 [("dNBR, summer 2024 to July 2025", earlier, DNBR_STYLE)],
                 outline, geobox, columns=1)

    rgb = {w: true_colour(*(composites[w].reflectance(b) for b in ("B04", "B03", "B02"))) for w in fire.windows}
    save_map(
        MAPS / f"{fire.name}_optical.jpg",
        [
            *((f"{w}: true colour", rgb[w], {}) for w in fire.windows),
            ("initial dNBR", np.where(water, np.nan, change["post"]), DNBR_STYLE),
            ("extended dNBR", np.where(water, np.nan, change["extended"]), DNBR_STYLE),
            ("extended severity class", np.where(water, 0, severity_class(change["extended"])), CLASS_STYLE),
        ],
        outline,
        geobox,
    )
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.4), sharey=True)
    bins = np.linspace(-0.5, 1.4, 96)
    for ax, (name, values) in zip(axes, change.items(), strict=True):
        ax.hist(values[land_in], bins, density=True, alpha=0.6, color="#b71c1c", label="inside NBAC")
        ax.hist(values[land_ring], bins, density=True, alpha=0.6, color="#2f7d32", label="0 to 2 km outside")
        for edge in DNBR_EDGES:
            ax.axvline(edge, color="black", linewidth=0.7, linestyle=":")
        ax.set(title=f"{'initial' if name == 'post' else name} dNBR", xlabel="dNBR (dotted: class limits)")
    axes[0].set_ylabel("density")
    axes[1].legend(frameon=False)
    fig.tight_layout()
    fig.savefig(MAPS / f"{fire.name}_histogram.jpg", dpi=110)
    plt.close(fig)
    # Reference for the radar check: clearly burned and clearly unburned land.
    return land_in & (change["post"] >= 0.27), land_ring & (change["post"] < 0.10), water


def radar(fire, geobox, burned, unburned, water, outline, out):
    out["s1"] = {}
    panels = []
    rng = np.random.default_rng(0)
    for polarisations in (("vv", "vh"), ("hh", "hv")):
        source = PlanetaryComputerSource(polarisations=polarisations)
        pre, post = (source.load_s1(geobox, *fire.windows[w]) for w in ("pre", "post"))
        key = "+".join(polarisations)
        if not pre.times or not post.times:
            out["s1"][key] = {"pre_passes": len(pre.times), "post_passes": len(post.times)}
            print(fire.name, key, out["s1"][key], flush=True)
            continue
        c = s1.change(pre, post)
        result = out["s1"][key] = {
            "orbit": c.orbit,
            "mixed_geometry": c.mixed_geometry,
            "pre_passes": sum(c.orbit in (None, o) for o in pre.orbits),
            "post_passes": sum(c.orbit in (None, o) for o in post.orbits),
            "coverage_pct": round(100 * float(np.isfinite(c.log_ratio(polarisations[1])).mean()), 1),
        }
        for band in polarisations:
            for label, ratio in (
                (band, c.log_ratio(band)),
                (f"{band}_5x5", smooth(c.log_ratio(band))),
            ):
                ok = np.isfinite(ratio)
                samples = [ratio[m & ok] for m in (burned, unburned)]
                if min(len(s) for s in samples) < 1000:
                    continue
                samples = [rng.choice(s, min(len(s), 200_000), replace=False) for s in samples]
                truth = np.repeat([1, 0], [len(s) for s in samples])
                result[label] = {
                    "burned_median_db": round(float(np.median(samples[0])), 2),
                    "unburned_median_db": round(float(np.median(samples[1])), 2),
                    # Share of burned and unburned pixel pairs the drop ranks correctly. 0.5 = chance.
                    "auc_drop": round(float(roc_auc_score(truth, -np.concatenate(samples))), 3),
                }
        for band in polarisations:
            panels.append((f"{band.upper()} change, orbit {c.orbit} (dB, 5x5 mean)",
                           np.where(water, np.nan, smooth(c.log_ratio(band))), RATIO_STYLE))
        print(fire.name, key, result, flush=True)
    if panels:
        save_map(MAPS / f"{fire.name}_radar.jpg", panels, outline, geobox, columns=2)


def first_views(fire, perimeter, epsg, out):
    """Every acquisition in the 40 days after the start, with the share of the fire it shows."""
    geobox = grid(perimeter, epsg, resolution=60)
    inside = mask_of(perimeter, geobox)
    window = (fire.start, fire.start + timedelta(40))
    rows = []
    scenes = PlanetaryComputerSource().load_s2(geobox, *window)
    clear = s2.clear_mask(scenes)
    smoke = s2.smoke_mask(scenes)
    for n, when in enumerate(scenes.times):
        refl = {b: np.clip(v[n].astype("float32") - scenes.offsets[n], 0, None) * 1e-4 for b, v in scenes.bands.items()}
        ratio = nbr(refl["B08"], refl["B12"])
        seen = clear[n] & inside
        row = {"sensor": "S2", "time": when.isoformat()[:16], "coverage_pct": pct(clear[n], inside)}
        if seen.any():
            row["smoke_suspect_pct"] = pct(smoke[n], seen)
            row["b02_p50_p90"] = [round(float(v), 3) for v in np.percentile(refl["B02"][seen], [50, 90])]
            row["nbr_p10_p50"] = [round(float(v), 2) for v in np.percentile(ratio[seen], [10, 50])]
        rows.append(row)
    for polarisations in (("vv", "vh"), ("hh", "hv")):
        stack = PlanetaryComputerSource(polarisations=polarisations).load_s1(geobox, *window)
        valid = np.isfinite(stack.bands[polarisations[0]])
        for n, when in enumerate(stack.times):
            rows.append({"sensor": "S1 " + "+".join(polarisations).upper(), "orbit": stack.orbits[n],
                         "time": when.isoformat()[:16], "coverage_pct": pct(valid[n], inside)})
    out["first_views"] = sorted(rows, key=lambda r: r["time"])
    for row in out["first_views"]:
        print("  ", row, flush=True)


def main():
    MAPS.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    nbac = gpd.read_file(f"zip://{NBAC}")
    for fire in FIRES:
        if sys.argv[1:] and fire.name not in sys.argv[1:]:
            continue
        record = nbac[nbac["GID"] == fire.gid]
        centre = record.to_crs(4326).geometry.iloc[0].centroid
        epsg = utm_epsg(centre.x, centre.y)
        outline = record.to_crs(epsg).geometry
        perimeter = outline.iloc[0]
        geobox = grid(perimeter, epsg)
        inside = mask_of(perimeter, geobox)
        ring = mask_of(perimeter.buffer(2000), geobox) & ~inside
        out = {"gid": fire.gid, "epsg": epsg, "shape": list(geobox.shape), "ha": round(float(inside.sum()) / 100)}
        print(fire.name, out, flush=True)
        first_views(fire, perimeter, epsg, out)
        burned, unburned, water = optical(fire, PlanetaryComputerSource(), geobox, inside, ring, outline, out)
        radar(fire, geobox, burned, unburned, water, outline, out)
        (WORK / f"{fire.name}.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
