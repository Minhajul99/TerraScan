import { authHeaders } from "../api/token";
import type { LegendEntry, ResultLayer } from "../api/types";
import { API_URL } from "../apiUrl";

const ZOOM = 14; // a pixel is about 6 m there, and the results have pixels of 10 m

/** The tile with this place, and how far into it the place is, from 0 to 1. */
export function tileAt(lng: number, lat: number, z: number) {
  const across = ((lng + 180) / 360) * 2 ** z;
  const down = ((1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) / 2) * 2 ** z;
  const [x, y] = [Math.floor(across), Math.floor(down)];
  return { x, y, right: across - x, below: down - y };
}

/**
 * The class at a place, null where the layer is empty. It reads the colour from the same tiles
 * that the map draws, so the note always says what the user sees.
 */
export async function classAt(
  layer: ResultLayer,
  lng: number,
  lat: number,
  signal: AbortSignal,
): Promise<LegendEntry | null> {
  const z = Math.min(ZOOM, layer.maxzoom);
  const { x, y, right, below } = tileAt(lng, lat, z);
  const path = layer.tiles
    .replace("{z}", String(z))
    .replace("{x}", String(x))
    .replace("{y}", String(y));
  const url = new URL(API_URL, window.location.href).origin + path;
  const answer = await fetch(url, { signal, headers: await authHeaders() });
  if (answer.status === 204 || answer.status === 404) return null; // no result in this tile
  if (!answer.ok) throw new Error(`tile: ${String(answer.status)}`);
  const colour = await colourAt(await answer.blob(), right, below);
  return layer.legend.find((entry) => entry.colour.toLowerCase() === colour) ?? null;
}

async function colourAt(tile: Blob, right: number, below: number): Promise<string | null> {
  // Without any correction, so that the colours stay exactly those of the legend.
  const image = await createImageBitmap(tile, { colorSpaceConversion: "none" });
  const pen = new OffscreenCanvas(1, 1).getContext("2d");
  pen?.drawImage(image, -Math.floor(right * image.width), -Math.floor(below * image.height));
  image.close();
  const [red = 0, green = 0, blue = 0, alpha = 0] = pen?.getImageData(0, 0, 1, 1).data ?? [];
  if (alpha === 0) return null;
  return `#${[red, green, blue].map((part) => part.toString(16).padStart(2, "0")).join("")}`;
}
