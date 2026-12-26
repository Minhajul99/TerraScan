import { meaningOf } from "../terms";

/** What a class of a layer means on the ground, under its name. */
export function Meaning({ layer, value }: { layer: string; value: number }) {
  const text = meaningOf(layer, value);
  return text && <span className="meaning">{text}</span>;
}
