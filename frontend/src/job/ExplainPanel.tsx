import { Problem } from "../api/Problem";
import type { Explanation, LegendEntry, TileStatus } from "../api/types";
import type { Sender } from "../api/useSend";

export interface Asked {
  tile: string | null;
  severity: number;
}

interface Props {
  tiles: TileStatus[];
  classes: LegendEntry[];
  asked: Asked;
  onAsked: (asked: Asked) => void;
  sender: Sender<Explanation>;
  onSend: () => void;
}

/** Which parts of a square made the model choose a class (Grad-CAM, spec §7.7). */
export function ExplainPanel({ tiles, classes, asked, onAsked, sender, onSend }: Props) {
  const { data, error, sending } = sender;
  return (
    <>
      <h3>Why the model chose a class</h3>
      <p>
        See which ground made the model choose a class. Pick a square on the map or here.
      </p>
      <div className="tools">
        <label>
          Square
          <select
            value={asked.tile ?? ""}
            onChange={(event) => {
              onAsked({ ...asked, tile: event.target.value || null });
            }}
          >
            <option value="">Choose</option>
            {tiles.map(({ tile_id }, i) => (
              <option key={tile_id} value={tile_id}>
                {i + 1}
              </option>
            ))}
          </select>
        </label>
        <label>
          Class
          <select
            value={asked.severity}
            onChange={(event) => {
              onAsked({ ...asked, severity: Number(event.target.value) });
            }}
          >
            {classes.map(({ value, label }) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <button type="button" className="main" disabled={!asked.tile || sending} onClick={onSend}>
        {sending ? "Looking…" : "Show what the model saw"}
      </button>
      {error && <Problem error={error} retry={onSend} />}
      {data && (
        <p role="status">
          <span className="swatch heat" aria-hidden /> The stronger the pink, the more that ground
          counted for “{data.label}”. It shows where the model looked, not whether it is right.
        </p>
      )}
    </>
  );
}
