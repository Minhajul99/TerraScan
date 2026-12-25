import type {
  LayerSpecification,
  Map as MapLibre,
  RasterSourceSpecification,
  StyleSpecification,
} from "maplibre-gl";

// The Canada Base Map of Natural Resources Canada: free, without a key (ADR 0025).
const CANADA = "https://maps-cartes.services.geo.ca/server2_serveur2/rest/services/BaseMaps";
const CANADA_CREDIT =
  '© <a href="https://open.canada.ca/en/open-government-licence-canada">' +
  "Natural Resources Canada, Open Government Licence – Canada</a>";

// Sentinel-2 images without clouds: free for non-commercial use, without a key (ADR 0028).
const EOX = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g";
const EOX_CREDIT =
  '<a href="https://cloudless.eox.at">EOxCloudless</a> by EOX IT Services GmbH ' +
  "(Contains modified Copernicus Sentinel data 2024)";

function raster(url: string, maxzoom: number, attribution: string): RasterSourceSpecification {
  return { type: "raster", tiles: [url], tileSize: 256, maxzoom, attribution };
}

function canada(name: string, maxzoom: number): RasterSourceSpecification {
  return raster(`${CANADA}/${name}/MapServer/tile/{z}/{y}/{x}`, maxzoom, CANADA_CREDIT);
}

/** What can lie under the results. The year is there because newer fires are not in the images. */
export const BACKGROUNDS = [
  { name: "plain", title: "Plain", layer: "land" },
  { name: "street", title: "Street", layer: "street" },
  { name: "satellite", title: "Satellite 2024", layer: "satellite" },
] as const;

export type Background = (typeof BACKGROUNDS)[number]["name"];

/** All backgrounds, with English place names above them. A browser asks only for what is shown. */
export const basemap: StyleSpecification = {
  version: 8,
  sources: {
    // There are no land tiles above zoom 15. MapLibre enlarges those.
    land: canada("CBMT_CBCT_GEOM_3857", 15),
    names: canada("CBMT_TXT_3857", 17),
    satellite: raster(`${EOX}/{z}/{y}/{x}.jpg`, 15, EOX_CREDIT), // pixels of 10 m
  },
  layers: [
    // Pale and nearly grey, so that the results are the only strong colours on the map.
    {
      id: "land",
      type: "raster",
      source: "land",
      paint: { "raster-saturation": -0.7, "raster-brightness-min": 0.12 },
    },
    { id: "street", type: "raster", source: "land" },
    { id: "satellite", type: "raster", source: "satellite" },
    { id: "names", type: "raster", source: "names" },
  ],
};

/** The style with only this background visible. */
export function withBackground(style: StyleSpecification, shown: Background): StyleSpecification {
  const hidden = new Set<string>(
    BACKGROUNDS.filter(({ name }) => name !== shown).map(({ layer }) => layer),
  );
  return {
    ...style,
    layers: style.layers.map((layer): LayerSpecification =>
      hidden.has(layer.id) ? { ...layer, layout: { visibility: "none" } } : layer,
    ),
  };
}

export function showBackground(map: MapLibre, shown: Background): void {
  for (const { name, layer } of BACKGROUNDS) {
    map.setLayoutProperty(layer, "visibility", name === shown ? "visible" : "none");
  }
}
