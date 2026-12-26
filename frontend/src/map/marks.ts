import type { Map as MapLibre } from "maplibre-gl";

/** The colour of what is likely affected. No severity class has it, and it shows on all of them. */
export const SIGNAL = "#e4ff3c";

const SIZE = 48; // px of the picture, which is shown at half of that
const RADIUS = 17;
const SMALL_RADIUS = 8;
const CORE = 4.5;
const BEATS = 6; // half breaths of the glow, after which it stays still
const BEAT_MS = 700;
const CALM = 0.55;

type Colour = [number, number, number];
const NEON: Colour = [228, 255, 60];
const PEAT: Colour = [43, 18, 48];
const SNOW: Colour = [255, 255, 255];

export interface Mark {
  width: number;
  height: number;
  data: Uint8ClampedArray;
}

/** Call paint for every pixel, with how far it is from the middle of a hexagon, and in which direction. */
function draw(paint: (distance: number, fromCorner: number) => [Colour, number]): Mark {
  const data = new Uint8ClampedArray(SIZE * SIZE * 4);
  for (let row = 0; row < SIZE; row++) {
    for (let column = 0; column < SIZE; column++) {
      const x = Math.abs(column + 0.5 - SIZE / 2);
      const y = Math.abs(row + 0.5 - SIZE / 2);
      const distance = Math.max(x, x / 2 + (y * Math.sqrt(3)) / 2);
      const degrees = (Math.atan2(y, x) * 180) / Math.PI;
      const [colour, alpha] = paint(distance, Math.abs((degrees % 60) - 30)); // 0 at a corner
      data.set([...colour, alpha * 255], (row * SIZE + column) * 4);
    }
  }
  return { width: SIZE, height: SIZE, data };
}

const part = (value: number) => Math.max(0, Math.min(1, value));
/** How much of a pixel a ring of this width covers. */
const ring = (distance: number, width: number, radius = RADIUS) =>
  part(width / 2 + 0.5 - Math.abs(distance - radius));
const disc = (distance: number, radius: number) => part(radius + 0.5 - distance);

/** The six corners of a hexagon around a bright core, like the sight of an instrument. */
export function likelyMark(): Mark {
  return draw((distance, fromCorner) => {
    const corner = part((17 - fromCorner) / 2);
    const casing = part((21 - fromCorner) / 2);
    const bright = Math.max(ring(distance, 3) * corner, disc(distance, CORE));
    const dark = Math.max(ring(distance, 7) * casing, disc(distance, CORE + 2.5));
    return bright > 0.5 ? [NEON, 1] : [PEAT, dark];
  });
}

/** A small hexagon with nothing inside: less certain, and quiet where there are many. */
export function possibleMark(): Mark {
  return draw((distance) =>
    ring(distance, 3, SMALL_RADIUS) > 0.5
      ? [SNOW, 1]
      : [PEAT, ring(distance, 6.5, SMALL_RADIUS)],
  );
}

export function glowMark(): Mark {
  return draw((distance) => [NEON, 0.8 * part(1 - distance / (SIZE / 2)) ** 1.5]);
}

export function addMarks(map: MapLibre): void {
  const marks = { likely: likelyMark(), possible: possibleMark(), glow: glowMark() };
  for (const [name, mark] of Object.entries(marks)) map.addImage(name, mark, { pixelRatio: 2 });
}

/** Let the glow breathe a few times, so that the eye finds the buildings. Returns how to stop it. */
export function pulse(map: MapLibre): () => void {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return () => undefined;
  const beats = Array.from({ length: BEATS }, (_, i) =>
    window.setTimeout(() => {
      const strength = i === BEATS - 1 ? CALM : i % 2 ? 0.15 : 1;
      map.setPaintProperty("building-glow", "icon-opacity", strength);
    }, i * BEAT_MS),
  );
  return () => {
    beats.forEach((beat) => {
      window.clearTimeout(beat);
    });
  };
}
