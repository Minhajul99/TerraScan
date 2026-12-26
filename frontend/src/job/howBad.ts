import type { ClassArea } from "../api/types";
import { whole } from "../words";

const UNBURNED = 1;
const HIGH = 4;
const UNKNOWN = 5;

export function burnedOf(classes: ClassArea[]): number {
  return classes
    .filter((c) => c.severity_class !== UNBURNED)
    .reduce((sum, c) => sum + c.area_km2, 0);
}

/** The result in plain words. Ground that only radar saw may have burned badly too, so it says so. */
export function howBad(classes: ClassArea[], ground: string): string {
  const areaOf = (value: number) =>
    classes.find((c) => c.severity_class === value)?.area_km2 ?? 0;
  const [burned, high, unknown] = [burnedOf(classes), areaOf(HIGH), areaOf(UNKNOWN)];
  const share = (area: number) => {
    const percent = (area / burned) * 100;
    return percent < 1 ? "under 1%" : `${whole(percent)}%`;
  };
  if (unknown === burned) return "Clouds or smoke hid how badly it burned.";
  const worst =
    high > 0
      ? `Most plants are gone on ${share(high)} of the ${ground}.`
      : "No place was found where most plants are gone.";
  return unknown > 0
    ? `${worst} On ${share(unknown)} of it, clouds or smoke hid how badly it burned.`
    : worst;
}
