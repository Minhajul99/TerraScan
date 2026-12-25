import type { Assets } from "../api/types";
import { day, measure, whole } from "../words";

const REASONS = {
  outside_region: "Buildings and roads are only known for Newfoundland and Labrador so far.",
  no_assets: "The building and road data is not loaded, so nobody has looked.",
  failed: "Looking up the buildings and roads did not work. The burn map itself is complete.",
};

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
  const total = buildings.reduce((sum, { count }) => sum + count, 0);
  const km = roads.reduce((sum, { length_km }) => sum + length_km, 0);
  const id = likelihood.replace(" ", "-");
  const classes = new Map([...buildings, ...roads].map((c) => [c.severity_class, c.label]));
  return (
    <section aria-labelledby={id}>
      <h3 id={id}>
        <span className={`swatch ${id}`} aria-hidden />
        {likelihood === "likely affected" ? "Likely affected" : "Possibly affected"}
      </h3>
      <p className="answer">
        {total === 1 ? "1 building" : `${whole(total)} buildings`} and {measure(km)} km of road
      </p>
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
      {likelihood === "possibly affected" && (
        <p className="hint">These stand on ground that burned lightly, or may not have burned.</p>
      )}
    </section>
  );
}
