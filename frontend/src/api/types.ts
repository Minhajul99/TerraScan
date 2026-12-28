// What the API sends, as in terrascan/api/. Only the fields that the app uses.
import type { Feature, FeatureCollection, LineString, MultiLineString, MultiPolygon, Point, Polygon } from "geojson";

export type Outline = Polygon | MultiPolygon;

export interface FireProperties {
  id: number;
  source: string;
  source_id: string;
  name: string | null;
  year: number;
  start_date: string | null;
  end_date: string | null;
  dates_disagree: boolean;
  area_ha: number;
  prescribed: boolean;
  has_outline: boolean;
}

export type Fire = Feature<Outline | Point, FireProperties>;

export interface FireList {
  type: "FeatureCollection";
  features: Fire[];
  truncated: boolean;
}

/** Both days are included, as "2025-08-03". */
export interface DateWindow {
  start: string;
  end: string;
}

/** The days of the images before and after the fire. */
export interface Windows {
  pre: DateWindow;
  post: DateWindow;
}

/** The answer of /windows/suggest, which also checks the area. */
export interface AreaCheck extends Windows {
  area_km2: number;
  tiles: number;
  season_mismatch: boolean;
  /** Days before the fire that are in the season of the post window. */
  pre_previous_year: DateWindow | null;
  warnings: string[];
}

export type Sensor = "s1" | "s2";

/** A closed ring of corners, in longitude and latitude. */
export type Corners = [number, number][];

export interface TileStatus {
  tile_id: string;
  year: number | null;
  status: "waiting" | "running" | "done" | "failed";
  outline: Corners;
}

export interface Job {
  id: string;
  job_type: string;
  status: string;
  geometry: Outline;
  fire_start: string;
  pre: DateWindow | null;
  post: DateWindow | null;
  sensors: Sensor[];
  season_mismatch: boolean;
  tiles_total: number;
  tiles_done: number;
  tiles_failed: number;
  tiles: TileStatus[];
  s1_newest: string | null;
  s2_newest: string | null;
  sev_model_version: string | null;
  sar_model_version: string | null;
  pipeline_version: string;
  message: string | null;
  disclaimer: string;
}

/** One row of the user's own maps. */
export interface MapSummary {
  id: string;
  status: string;
  /** The known fire with the same area. */
  fire: Pick<FireProperties, "name" | "source_id"> | null;
  /** A rough one, only to look at. */
  outline: Outline;
  fire_start: string;
  /** With the time, as "2025-12-26T15:00:00Z". */
  created_at: string;
  burned_km2: number | null;
  tiles_total: number;
  tiles_done: number;
  tiles_failed: number;
}

export interface MapList {
  maps: MapSummary[];
  /** There are older ones. */
  truncated: boolean;
  disclaimer: string;
}

export interface LegendEntry {
  value: number;
  label: string;
  colour: string;
}

export interface ResultLayer {
  name: string;
  title: string;
  /** A path on the API's server, with {z}, {x} and {y}. */
  tiles: string;
  minzoom: number;
  maxzoom: number;
  /** Empty for a photo. */
  legend: LegendEntry[];
}

export interface LayerList {
  layers: ResultLayer[];
}

export interface ClassArea {
  severity_class: number;
  label: string;
  area_km2: number;
  /** The model was less than 50% sure. Not part of area_km2. */
  uncertain_km2: number;
}

export interface LandArea {
  /** A class of ESA WorldCover. */
  land: number;
  label: string;
  classes: ClassArea[];
}

export interface Severity {
  classes: ClassArea[];
  /** The most burned kind first. Empty for a result, and missing in an API, from before ADR 0031. */
  land?: LandArea[];
  /** The land map is not older than the fire. */
  land_is_later?: boolean;
}

export interface AssetProperties {
  asset_type: "building" | "road";
  severity_class: number;
}

export type AssetShapes = FeatureCollection<
  Outline | LineString | MultiLineString,
  AssetProperties
>;

interface AssetClass {
  severity_class: number;
  label: string;
  /** "likely affected" or "possibly affected" */
  likelihood: string;
}

export interface Assets {
  exposure: "available" | "not_available";
  reason: "outside_region" | "no_assets" | "failed" | null;
  buildings: (AssetClass & { source: "osm" | "msft"; count: number })[];
  roads: (AssetClass & { length_km: number })[];
  assets: AssetShapes;
  truncated: boolean;
  osm_date: string | null;
  msft_date: string | null;
}

export interface RecoveryYear {
  year: number;
  severity_class: number;
  label: string;
  ndvi_mean: number | null;
  nbr_mean: number | null;
  control_nbr_mean: number | null;
  /** 1 is the level of unburned forest nearby in the same summer. */
  recovery_index: number | null;
  valid_fraction: number;
}

export interface Recovery {
  job_id: string;
  status: string;
  years: number[];
  series: RecoveryYear[];
  /** Years with unburned forest nearby to compare with. Missing in an API from before ADR 0033. */
  maps?: { year: number; tiles: string }[];
  legend?: LegendEntry[];
}

export interface Explanation {
  tile_id: string;
  class_id: number;
  label: string;
  /** A PNG as a data URL. */
  image: string;
  outline: Corners;
}
