import type { Outline } from "../api/types";
import { Facts } from "../Facts";
import { TermTip } from "../Tip";
import { measure, whole } from "../words";
import { MAX_AREA_KM2, measuresOf } from "./size";

interface Props {
  shape: Outline;
  /** The exact size, once the API has checked the area. */
  km2?: number | null | undefined;
  /** How many squares of the map grid it needs. */
  squares?: number | null | undefined;
}

/** The size and place of an area. */
export function AreaFacts({ shape, km2, squares }: Props) {
  const found = measuresOf(shape);
  const size = km2 ?? found.km2;
  const { lon, lat } = found.centre;
  return (
    <div className="card area-facts">
      <p className="answer">{measure(size)} km²</p>
      <progress
        max={MAX_AREA_KM2}
        value={Math.min(size, MAX_AREA_KM2)}
        aria-label={`Part of the ${String(MAX_AREA_KM2)} km² that one map can have`}
      />
      <p className="hint">One map can have up to {MAX_AREA_KM2} km².</p>
      <Facts
        rows={[
          ["West to east", `${measure(found.widthKm)} km`],
          ["South to north", `${measure(found.heightKm)} km`],
          ["Map squares", squares ? whole(squares) : null, <TermTip key="tip" term="squares" />],
        ]}
      />
      <details>
        <summary>More about the area</summary>
        <Facts
          rows={[
            ["In hectares", `${whole(size * 100)} ha`],
            ["Length of the edge", `${measure(found.edgeKm)} km`],
            [
              "Centre",
              `${Math.abs(lat).toFixed(2)}° ${lat < 0 ? "S" : "N"}, ${Math.abs(lon).toFixed(2)}° ${lon < 0 ? "W" : "E"}`,
            ],
          ]}
        />
      </details>
    </div>
  );
}
