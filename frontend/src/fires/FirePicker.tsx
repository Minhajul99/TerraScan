import type { ApiState } from "../api/useApi";
import { Problem } from "../api/Problem";
import type { Fire, FireList } from "../api/types";
import { MAX_AREA_KM2 } from "../area/size";
import { StepHeading } from "../StepHeading";
import { day, fireName, hectares } from "../words";

export const FIRST_YEAR = 2017; // the first year with images (spec §2)

interface Props {
  fires: ApiState<FireList>;
  year: number | null;
  onYear: (year: number | null) => void;
  onPick: (fire: Fire) => void;
  onDraw: () => void;
  /** The fire under the mouse, here or on the map. */
  hovered: number | null;
  onHover: (fireId: number | null) => void;
  /** The user came back here from a later step. */
  returned: boolean;
}

export function FirePicker({ fires, year, onYear, onPick, onDraw, hovered, onHover, returned }: Props) {
  const thisYear = new Date().getUTCFullYear();
  const years = Array.from({ length: thisYear - FIRST_YEAR + 1 }, (_, i) => thisYear - i);
  const list = fires.error ? undefined : (fires.data ?? fires.latest);
  return (
    <section aria-labelledby="picker" className="picker">
      <StepHeading id="picker" focus={returned}>
        Choose a fire
      </StepHeading>
      <p>
        Pick a known fire below or on the map. If yours is not there, draw the burned area.
      </p>
      <div className="tools">
        <label>
          Year
          <select
            value={year ?? ""}
            onChange={(event) => {
              onYear(event.target.value ? Number(event.target.value) : null);
            }}
          >
            <option value="">All years</option>
            {years.map((y) => (
              <option key={y}>{y}</option>
            ))}
          </select>
        </label>
        <button type="button" onClick={onDraw}>
          Draw the area
        </button>
      </div>
      {fires.error && <Problem error={fires.error} retry={fires.retry} />}
      {!list && fires.loading && <p role="status">Loading the fires…</p>}
      {list && (
        <>
          <p role="status" className="hint">
            {list.features.length === 0
              ? "No known fires in this view. Move the map or choose another year."
              : list.truncated
                ? `The ${String(list.features.length)} largest fires in this view. Zoom in or choose a year to see others.`
                : `Known fires in this view: ${String(list.features.length)}`}
          </p>
          <ul className="fires" aria-label="Fires" aria-busy={fires.loading}>
            {list.features.map((fire) => (
              <FireItem
                key={fire.properties.id}
                fire={fire}
                hot={fire.properties.id === hovered}
                onPick={onPick}
                onHover={onHover}
              />
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

interface ItemProps extends Pick<Props, "onPick" | "onHover"> {
  fire: Fire;
  hot: boolean;
}

function FireItem({ fire, hot, onPick, onHover }: ItemProps) {
  const about = fire.properties;
  const show = () => {
    onHover(about.id);
  };
  const hide = () => {
    onHover(null);
  };
  return (
    <li>
      <button
        type="button"
        className={hot ? "hot" : undefined}
        onClick={() => {
          onPick(fire);
        }}
        onMouseEnter={show}
        onMouseLeave={hide}
        onFocus={show}
        onBlur={hide}
      >
        <strong>{fireName(about)}</strong>
        <span className="when">{about.start_date ? day(about.start_date) : about.year}</span>
        <span className="size">{hectares(about.area_ha)}</span>
        {about.prescribed && <span className="extra">Planned burn</span>}
        {about.area_ha > MAX_AREA_KM2 * 100 && (
          <span className="extra">Too large for one area, you draw a part</span>
        )}
        {!about.has_outline && <span className="extra">There is no outline, you draw it</span>}
      </button>
    </li>
  );
}
