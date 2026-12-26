import type { Assets, LandArea } from "../api/types";
import { TermTip } from "../Tip";
import { measure } from "../words";
import { countOf, REASONS } from "./AffectedAssets";
import { burnedOf } from "./howBad";
import { Mark } from "./Mark";

const BUILT_UP = 50; // of ESA WorldCover

interface Props {
  assets: Assets;
  land: LandArea[];
  marked: boolean;
  onMark: (marked: boolean) => void;
}

/** What people built on the ground that burned. Satellites do not see what happened to it. */
export function PropertyCard({ assets, land, marked, onMark }: Props) {
  const known = assets.exposure === "available";
  const builtUp = burnedOf(land.find((kind) => kind.land === BUILT_UP)?.classes ?? []);
  return (
    <section className="scan" aria-labelledby="property">
      <div className="heading">
        <h3 id="property">Property</h3>
        <TermTip term="likely" />
      </div>
      {known ? (
        <ul className="counts">
          {["likely affected", "possibly affected"].map((likelihood) => (
            <li key={likelihood}>
              <Mark likely={likelihood === "likely affected"} />
              <span>
                <strong>{countOf(assets, likelihood)}</strong>
                <span className="meaning">{likelihood}</span>
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p>{REASONS[assets.reason ?? "failed"]}</p>
      )}
      {builtUp > 0 && <p>{measure(builtUp)} km² of built-up land burned.</p>}
      <p className="quiet-note">
        Nobody has checked the buildings themselves. A building on burned ground can still be fine.
      </p>
      {known && assets.assets.features.length > 0 && (
        <button
          type="button"
          aria-pressed={marked}
          onClick={() => {
            onMark(!marked);
          }}
        >
          Mark them on the map
        </button>
      )}
    </section>
  );
}
