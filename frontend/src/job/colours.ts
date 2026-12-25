import type { LayerList } from "../api/types";

/** The colour of each severity class, as the API draws it on the map. */
export type Colours = ReadonlyMap<number, string>;

export function coloursOf(list: LayerList | undefined): Colours {
  const best = list?.layers.find(({ name }) => name === "best");
  return new Map(best?.legend.map(({ value, colour }) => [value, colour]));
}
