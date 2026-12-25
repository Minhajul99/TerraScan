import type { ResultLayer } from "../api/types";
import { Swatch } from "./Swatch";

interface Props {
  layers: ResultLayer[];
  shown: ResultLayer;
  onShow: (name: string) => void;
  /** null when there is nothing to compare with. */
  comparing: boolean | null;
  onCompare: (comparing: boolean) => void;
}

/** What the map shows, and what its colours mean. */
export function MapKey({ layers, shown, onShow, comparing, onCompare }: Props) {
  return (
    <section className="key" aria-label="Map key">
      <label>
        Map shows
        <select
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
      </label>
      {shown.legend.length > 0 && (
        <ul className="legend">
          {shown.legend.map(({ value, label, colour }) => (
            <li key={value}>
              <Swatch colour={colour} />
              {label}
            </li>
          ))}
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
