/** The words that not everybody knows. The question marks and "How it works" use the same texts. */
export const TERMS = {
  severity: {
    name: "Burn severity",
    text: "How much the fire changed the plants and the soil. It is estimated from satellite images from before and after the fire.",
  },
  unburned: { name: "Unburned", text: "The ground looks about the same as before the fire." },
  low: { name: "Low severity", text: "Burned lightly. Many plants usually survive." },
  moderate: {
    name: "Moderate severity",
    text: "In between: some plants survived, others did not.",
  },
  high: { name: "High severity", text: "Most of the plants above the ground are gone." },
  unknown: {
    name: "Burned, severity unknown",
    text: "Clouds or smoke hid the ground, so only radar saw it. Radar shows that it burned, but not how badly.",
  },
  likely: {
    name: "Likely affected",
    text: "Buildings within 10 m of ground with moderate or high severity, or that burned with unknown severity, and roads across it. Nobody has checked the buildings themselves.",
  },
  possibly: {
    name: "Possibly affected",
    text: "The same for ground with low severity. This is less certain.",
  },
  forest: {
    name: "Forest",
    text: "Where trees grew in 2021, from the free ESA WorldCover map. Each cell in the picture is a piece of the forest that burned, in the colour of the map.",
  },
  days: {
    name: "Images to compare",
    text: "All images from these days are combined into one picture before the fire and one after it. That way, clouds in one image can be filled in from another.",
  },
  squares: {
    name: "Map squares",
    text: "The area is worked out in squares of 2.56 km. More squares take longer.",
  },
  newest: {
    name: "Newest image",
    text: "The last satellite image in this map. What happened after that day is not in it.",
  },
  recovery: {
    name: "Recovery",
    text: "Compares burned ground with unburned forest nearby. In the chart, 1 means that it is back to the level of that forest.",
  },
  ndvi: { name: "NDVI", text: "How green the ground is. Dense, healthy plants are close to 1." },
  nbr: {
    name: "NBR",
    text: "Measures plants and moisture with infrared light. It drops after a fire and rises when plants return.",
  },
  clear: { name: "Clear view", text: "How much of the ground was seen without clouds that summer." },
} as const;

export type Term = keyof typeof TERMS;

/** The classes of the API. */
export const CLASS_TERMS: Partial<Record<number, Term>> = {
  1: "unburned",
  2: "low",
  3: "moderate",
  4: "high",
  5: "unknown",
};

const MEANINGS: Partial<Record<number, string>> = {
  1: "Looks about the same as before",
  2: "Many plants usually survive",
  3: "Some plants survived, others did not",
  4: "Most plants are gone",
  5: "Clouds or smoke hid how badly",
};

/** What a class means on the ground, in a few words. The other layers use the numbers differently. */
export function meaningOf(layer: string, value: number): string | undefined {
  return ["best", "severity", "forest"].includes(layer) ? MEANINGS[value] : undefined;
}

/** What each layer of a result shows, by the name that the API gives it. */
const LAYERS: Partial<Record<string, string>> = {
  best: "Burn severity from optical images where the sky was clear, and radar where it was not.",
  severity: "Burn severity from optical images only. It is empty under clouds and smoke.",
  forest: "Burn severity, only where trees grew in 2021.",
  radar: "What burned, from radar only. Radar sees through clouds and smoke.",
  source: "Which satellite each part of “Best available” comes from.",
  before: "The ground before the fire, in natural colours.",
  after: "The ground after the fire, in natural colours. Burned ground is mostly dark brown.",
};

export const SUMMER = "recovery-"; // the names of the maps of the summers start with it

export function aboutLayer(name: string): string | undefined {
  return name.startsWith(SUMMER)
    ? "How green the burned ground was that summer, next to unburned forest nearby in the same summer."
    : LAYERS[name];
}
