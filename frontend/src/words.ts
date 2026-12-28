import type { FireProperties } from "./api/types";

const dates = new Intl.DateTimeFormat("en-CA", { dateStyle: "medium", timeZone: "UTC" });
const numbers = new Intl.NumberFormat("en-CA", { maximumFractionDigits: 0 });

const tenths = new Intl.NumberFormat("en-CA", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** 1234 as "1,234". */
export function whole(value: number): string {
  return numbers.format(value);
}

/** A length or an area: "12.3", and never "0.0" for something that is there. */
export function measure(value: number): string {
  return value > 0 && value < 0.05 ? "under 0.1" : tenths.format(value);
}

/** "2025-08-03" as "Aug 3, 2025". */
export function day(iso: string): string {
  return dates.format(new Date(`${iso}T00:00:00Z`));
}

/** The day of a moment, where the user is. */
export function dayOf(moment: string): string {
  return new Intl.DateTimeFormat("en-CA", { dateStyle: "medium" }).format(new Date(moment));
}

/** "Aug 24 to Sep 23, 2024", with both years when they differ. */
export function range(start: string, end: string): string {
  const first = day(start);
  const sameYear = start.slice(0, 4) === end.slice(0, 4);
  return `${sameYear ? first.replace(/, \d+$/, "") : first} to ${day(end)}`;
}

export function fireName(fire: Pick<FireProperties, "name" | "source_id">): string {
  return fire.name ?? `Fire ${fire.source_id}`;
}

export function hectares(area: number): string {
  return area < 1 ? "under 1 ha" : `${numbers.format(area)} ha`;
}
