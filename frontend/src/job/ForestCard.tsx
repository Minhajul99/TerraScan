import type { Severity } from "../api/types";
import { Facts } from "../Facts";
import { TermTip } from "../Tip";
import { measure } from "../words";
import type { Colours } from "./colours";
import { Hive } from "./Hive";
import { burnedOf, howBad } from "./howBad";

const FOREST = 10; // of ESA WorldCover

interface Props {
  severity: Severity;
  colours: Colours;
  /** Whether the map shows only the forest. null when this result has no such layer. */
  alone: boolean | null;
  onAlone: (alone: boolean) => void;
}

/** What the fire did to the forest, and to other kinds of land. */
export function ForestCard({ severity, colours, alone, onAlone }: Props) {
  const { land = [], land_is_later: isLater } = severity;
  const forest = land.find((kind) => kind.land === FOREST)?.classes ?? [];
  const burned = burnedOf(forest);
  const others = land
    .filter((kind) => kind.land !== FOREST)
    .map(({ label, classes }) => ({ label, area: burnedOf(classes) }))
    .filter(({ area }) => area > 0);
  return (
    <section className="scan" aria-labelledby="forest">
      <div className="heading">
        <h3 id="forest">Forest</h3>
        <TermTip term="forest" />
      </div>
      {land.length === 0 ? (
        <p>This map does not know the kind of land yet. Map this fire again to see it.</p>
      ) : (
        <>
          <p className="answer">
            {burned > 0 ? `${measure(burned)} km² of forest burned` : "No burned forest was found"}
          </p>
          {burned > 0 && (
            <>
              <Hive classes={forest} colours={colours} />
              <p>{howBad(forest, "burned forest")}</p>
            </>
          )}
          {others.length > 0 && (
            <details>
              <summary>Other land that burned</summary>
              <Facts rows={others.map(({ label, area }) => [label, `${measure(area)} km²`])} />
            </details>
          )}
          {isLater && (
            <p className="quiet-note">
              The land map is from 2021. Forest that burned before that can be missing here.
            </p>
          )}
          {alone !== null && burned > 0 && (
            <button
              type="button"
              aria-pressed={alone}
              onClick={() => {
                onAlone(!alone);
              }}
            >
              Only forest on the map
            </button>
          )}
        </>
      )}
    </section>
  );
}
