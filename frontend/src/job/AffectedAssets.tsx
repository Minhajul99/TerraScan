import type { Assets } from "../api/types";
import { TermTip } from "../Tip";
import { day, measure, whole } from "../words";
import { Mark } from "./Mark";

export const REASONS = {
  outside_region: "Buildings and roads are only known for Newfoundland and Labrador so far.",
  no_assets: "The building and road data is not loaded, so nobody has looked.",
  failed: "Looking up the buildings and roads did not work. The burn map itself is complete.",
};

/** "203 buildings and 12.3 km of road" */
export function countOf({ buildings, roads }: Assets, likelihood: string): string {
  const count = buildings
    .filter((b) => b.likelihood === likelihood)
    .reduce((sum, b) => sum + b.count, 0);
  const km = roads
    .filter((r) => r.likelihood === likelihood)
    .reduce((sum, r) => sum + r.length_km, 0);
  return `${count === 1 ? "1 building" : `${whole(count)} buildings`} and ${measure(km)} km of road`;
}

/** Buildings and roads on burned ground. Low severity stands apart: it is less certain. */
export function AffectedAssets({ found }: { found: Assets }) {
  if (found.exposure !== "available") return <p>{REASONS[found.reason ?? "failed"]}</p>;
  const dates = [
    found.osm_date && `OpenStreetMap of ${day(found.osm_date)}`,
    found.msft_date && `Microsoft building footprints of ${day(found.msft_date)}`,
  ].filter(Boolean);
  return (
    <>
      {["likely affected", "possibly affected"].map((likelihood) => (
        <Group key={likelihood} likelihood={likelihood} found={found} />
      ))}
      {found.truncated && (
        <p>There are too many to draw. The map shows the most serious ones, the numbers are complete.</p>
      )}
      <p className="hint">
        {dates.length > 0 && `Shapes from ${dates.join(" and ")}. `}
        Anything built or removed since then is not counted, and small buildings can be missing.
      </p>
    </>
  );
}

function Group({ likelihood, found }: { likelihood: string; found: Assets }) {
  const buildings = found.buildings.filter((b) => b.likelihood === likelihood);
  const roads = found.roads.filter((r) => r.likelihood === likelihood);
  const isLikely = likelihood === "likely affected";
  const id = likelihood.replace(" ", "-");
  const classes = new Map([...buildings, ...roads].map((c) => [c.severity_class, c.label]));
  return (
    <section aria-labelledby={id}>
      <div className="heading">
        <h3 id={id}>
          <Mark likely={isLikely} />
          {isLikely ? "Likely affected" : "Possibly affected"}
        </h3>
        <TermTip term={isLikely ? "likely" : "possibly"} />
      </div>
      <p className="answer">{countOf(found, likelihood)}</p>
      {classes.size > 1 && (
        <table className="numbers">
          <thead>
            <tr>
              <th scope="col">Ground</th>
              <th scope="col">Buildings</th>
              <th scope="col">Roads</th>
            </tr>
          </thead>
          <tbody>
            {[...classes].map(([value, label]) => (
              <tr key={value}>
                <th scope="row">{label}</th>
                <td>
                  {whole(
                    buildings
                      .filter((b) => b.severity_class === value)
                      .reduce((sum, { count }) => sum + count, 0),
                  )}
                </td>
                <td>
                  {measure(roads.find((r) => r.severity_class === value)?.length_km ?? 0)} km
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {!isLikely && (
        <p className="hint">These stand on ground that burned lightly, or may not have burned.</p>
      )}
    </section>
  );
}
