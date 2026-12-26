import type { Severity } from "../api/types";
import { CLASS_TERMS } from "../terms";
import { TermTip } from "../Tip";
import { measure } from "../words";
import type { Colours } from "./colours";
import { Swatch } from "./Swatch";

/** The area of each class, as a table with bars. */
export function BurnedArea({ severity, colours }: { severity: Severity; colours: Colours }) {
  const { classes } = severity;
  const largest = Math.max(...classes.map(({ area_km2 }) => area_km2), 0);
  const uncertain = classes.reduce((sum, c) => sum + c.uncertain_km2, 0);
  return (
    <>
      <div className="heading">
        <h3>How badly it burned</h3>
        <TermTip term="severity" />
      </div>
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
              <th scope="row">
                {c.label} <ClassTip value={c.severity_class} />
              </th>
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

function ClassTip({ value }: { value: number }) {
  const term = CLASS_TERMS[value];
  return term && <TermTip term={term} />;
}
