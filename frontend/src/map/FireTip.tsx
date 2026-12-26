import type { FireProperties } from "../api/types";
import { day, fireName, hectares } from "../words";

export interface Spot {
  x: number;
  y: number;
}

/** What the fire under the pointer is. The list has the same for the keyboard and for touch. */
export function FireTip({ fire, at }: { fire: FireProperties; at: Spot }) {
  return (
    <div className="tip" style={{ left: at.x, top: at.y }} aria-hidden>
      <strong>{fireName(fire)}</strong>
      <span>
        {fire.start_date ? day(fire.start_date) : fire.year}, {hectares(fire.area_ha)}
      </span>
      <span>Click to choose it</span>
    </div>
  );
}
