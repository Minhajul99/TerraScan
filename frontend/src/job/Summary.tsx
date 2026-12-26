import type { Severity } from "../api/types";
import { measure } from "../words";
import { burnedOf, howBad } from "./howBad";

/** The main answer of a result, before all the details. */
export function Summary({ severity, disclaimer }: { severity?: Severity | undefined; disclaimer: string }) {
  const classes = severity?.classes ?? [];
  const burned = burnedOf(classes);
  return (
    <div className="card">
      {severity && burned === 0 && <p className="answer">No burned ground was found.</p>}
      {burned > 0 && (
        <>
          <p className="answer">About {measure(burned)} km² burned.</p>
          <p className="how-bad">{howBad(classes, "burned ground")}</p>
        </>
      )}
      <p className="disclaimer">{disclaimer}</p>
    </div>
  );
}
