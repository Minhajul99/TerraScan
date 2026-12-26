import type { ResultLayer } from "../api/types";
import { aboutLayer } from "../terms";
import { Tip } from "../Tip";
import { Mark } from "./Mark";
import { Meaning } from "./Meaning";
import { Swatch } from "./Swatch";

interface Props {
  layers: ResultLayer[];
  shown: ResultLayer;
  /** Whether buildings and roads are marked. */
  marked: boolean;
  onShow: (name: string) => void;
  /** null when there is nothing to compare with. */
  comparing: boolean | null;
  onCompare: (comparing: boolean) => void;
}

/** What the map shows, and what its colours mean. */
export function MapKey({ layers, shown, marked, onShow, comparing, onCompare }: Props) {
  const about = aboutLayer(shown.name);
  return (
    <section className="key" aria-label="Map key">
      <div className="shows">
        <label htmlFor="map-shows">Map shows</label>
        {about && <Tip about={shown.title} text={about} />}
        <select
          id="map-shows"
          value={shown.name}
          onChange={(event) => {
            onShow(event.target.value);
          }}
        >
          {layers.map(({ name, title }) => (
            <option key={name} value={name}>
              {title}
            </option>
          ))}
        </select>
      </div>
      {shown.legend.length > 0 && (
        <ul className="legend">
          {shown.legend.map(({ value, label, colour }) => (
            <li key={value}>
              <Swatch colour={colour} />
              <span>
                {label}
                <Meaning layer={shown.name} value={value} />
              </span>
            </li>
          ))}
        </ul>
      )}
      {marked && (
        <ul className="legend marks">
          <li>
            <Mark likely />
            Likely affected building
          </li>
          <li>
            <Mark likely={false} />
            Possibly affected building
          </li>
        </ul>
      )}
      {comparing !== null && (
        <label className="choice">
          <input
            type="checkbox"
            checked={comparing}
            onChange={(event) => {
              onCompare(event.target.checked);
            }}
          />
          <span>Compare with the photo before the fire</span>
        </label>
      )}
    </section>
  );
}
