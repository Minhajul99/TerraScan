import type { Severity } from "../api/types";
import { measure } from "../words";
import type { Colours } from "./colours";
import { Swatch } from "./Swatch";

const UNBURNED = 1;

/** The area of each class, as a table with bars. */
export function BurnedArea({ severity, colours }: { severity: Severity; colours: Colours }) {
  const { classes } = severity;
  const largest = Math.max(...classes.map(({ area_km2 }) => area_km2), 0);
  const burned = classes
    .filter((c) => c.severity_class !== UNBURNED)
    .reduce((sum, c) => sum + c.area_km2, 0);
  const uncertain = classes.reduce((sum, c) => sum + c.uncertain_km2, 0);
  return (
    <>
      <p className="answer">About {measure(burned)} km² burned.</p>
      <table className="bars">
        <caption className="quiet">Area of each class in km²</caption>
        <thead className="quiet">
          <tr>
            <th scope="col">Class</th>
            <th scope="col">Area</th>
          </tr>
        </thead>
        <tbody>
          {classes.map((c) => (
            <tr key={c.severity_class}>
              <th scope="row">{c.label}</th>
              <td>
                <span
                  className="bar"
                  aria-hidden
                  style={{
                    width: `${String(largest ? (c.area_km2 / largest) * 100 : 0)}%`,
                    background: colours.get(c.severity_class),
                  }}
                />
                <span className="value">{measure(c.area_km2)} km²</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {uncertain > 0 && (
        <details>
          <summary>Another {measure(uncertain)} km² is uncertain</summary>
          <p>
            The model was less than 50% sure of the class there. This is not part of the areas
            above.
          </p>
          <ul className="legend">
            {classes
              .filter((c) => c.uncertain_km2 > 0)
              .map((c) => (
                <li key={c.severity_class}>
                  <Swatch colour={colours.get(c.severity_class)} />
                  {c.label}: {measure(c.uncertain_km2)} km²
                </li>
              ))}
          </ul>
        </details>
      )}
    </>
  );
}
