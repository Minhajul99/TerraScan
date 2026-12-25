import type { Polygon } from "geojson";
import type { Map as MapLibre } from "maplibre-gl";
import { TerraDraw, TerraDrawPolygonMode } from "terra-draw";
import { TerraDrawMapLibreGLAdapter } from "terra-draw-maplibre-gl-adapter";

import { INK } from "./colours";

interface Listeners {
  /** The shape so far, null when there is no surface yet. */
  onSketch: (shape: Polygon | null) => void;
  onDrawn: (shape: Polygon) => void;
}

/** Let the user draw one polygon. Returns the function that stops it. */
export function startDrawing(map: MapLibre, { onSketch, onDrawn }: Listeners): () => void {
  const draw = new TerraDraw({
    adapter: new TerraDrawMapLibreGLAdapter({ map }),
    modes: [
      new TerraDrawPolygonMode({
        styles: {
          fillColor: INK,
          fillOpacity: 0.15,
          outlineColor: INK,
          outlineWidth: 3,
          closingPointColor: "#ffffff",
          closingPointWidth: 7,
          closingPointOutlineColor: INK,
          closingPointOutlineWidth: 3,
        },
      }),
    ],
  });

  function sketch(): Polygon | null {
    for (const { geometry } of draw.getSnapshot()) {
      // Three corners and the first one again.
      if (geometry.type === "Polygon" && (geometry.coordinates[0]?.length ?? 0) >= 4) {
        return geometry;
      }
    }
    return null;
  }

  draw.on("change", () => {
    onSketch(sketch());
  });
  draw.on("finish", () => {
    const shape = sketch();
    if (shape) onDrawn(shape);
  });
  draw.start();
  draw.setMode("polygon");
  return () => {
    draw.stop();
  };
}
