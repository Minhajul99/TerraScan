import { Problem } from "../api/Problem";
import type { AreaCheck, FireProperties, Outline, Windows } from "../api/types";
import { type ApiState, useApi } from "../api/useApi";
import { StepHeading } from "../StepHeading";
import { Advice } from "../windows/Advice";
import { WindowPicker } from "../windows/WindowPicker";
import { areaKm2, MAX_AREA_KM2 } from "./size";
import { StartForm } from "./StartForm";

export interface Dates {
  /** "2025-08-03", or empty when not known. */
  start: string;
  end: string;
}

interface Props {
  title: string;
  fire: FireProperties | null;
  outline: ApiState<Outline>;
  drawn: boolean;
  dates: Dates;
  onDates: (dates: Dates) => void;
  /** The days that the user chose, null for the suggested ones. */
  windows: Windows | null;
  onWindows: (windows: Windows | null) => void;
  onDraw: () => void;
  onBack: () => void;
  onStarted: (jobId: string) => void;
}

/** The area and dates of the fire, checked by the API. */
export function AreaPanel(props: Props) {
  const { title, fire, outline, drawn, dates, onDates, windows, onWindows, onDraw, onBack, onStarted } = props;
  const today = new Date().toISOString().slice(0, 10);
  return (
    <section aria-labelledby="area">
      <StepHeading id="area" focus onBack={onBack}>
        {title}
      </StepHeading>
      <div className="dates">
        <label>
          Fire started
          <input
            type="date"
            max={today}
            value={dates.start}
            onChange={(event) => {
              onDates({ ...dates, start: event.target.value });
            }}
          />
        </label>
        <label>
          Fire ended
          <input
            type="date"
            max={today}
            value={dates.end}
            aria-describedby="still-burning"
            onChange={(event) => {
              onDates({ ...dates, end: event.target.value });
            }}
          />
        </label>
      </div>
      <p id="still-burning" className="hint">
        Leave the end empty if the fire still burns or you do not know it.
      </p>
      {fire?.dates_disagree && (
        <p className="problem">
          The sources disagree about the dates of this fire. Check them before you go on.
        </p>
      )}
      {outline.error && (
        <Problem error={outline.error} retry={outline.retry}>
          <button type="button" onClick={onDraw}>
            Draw the area
          </button>
        </Problem>
      )}
      {outline.loading && <p role="status">Loading the outline…</p>}
      {outline.data && (
        <Check
          outline={outline.data}
          dates={dates}
          drawn={drawn}
          windows={windows}
          onWindows={onWindows}
          onDraw={onDraw}
          onStarted={onStarted}
        />
      )}
    </section>
  );
}

interface CheckProps {
  outline: Outline;
  dates: Dates;
  drawn: boolean;
  windows: Windows | null;
  onWindows: (windows: Windows | null) => void;
  onDraw: () => void;
  onStarted: (jobId: string) => void;
}

const TYPING_MS = 300;

/** The size of the area and the days to compare. The API suggests the days and checks changes. */
function Check(props: CheckProps) {
  const { outline, dates, drawn, windows, onWindows, onDraw, onStarted } = props;
  // Our size is up to 1% off, so close to the limit the API decides.
  const km2 = areaKm2(outline);
  const tooLarge = km2 > MAX_AREA_KM2 * 1.01;
  const about = { fire_start: dates.start, fire_end: dates.end || null, geometry: outline };
  const suggestion = useApi<AreaCheck>(
    tooLarge || !dates.start ? null : { path: "/windows/suggest", body: about },
    TYPING_MS,
  );
  const complete =
    windows && [windows.pre, windows.post].every(({ start, end }) => start !== "" && end !== "");
  const own = useApi<AreaCheck>(
    complete ? { path: "/windows/suggest", body: { ...about, ...windows } } : null,
    TYPING_MS,
  );

  const again = (
    <button type="button" onClick={onDraw}>
      {drawn ? "Draw it again" : "Draw the area"}
    </button>
  );
  if (tooLarge) {
    return (
      <div role="alert" className="problem">
        <p>
          This area is about {km2.toFixed(0)} km². It can be at most {MAX_AREA_KM2} km².
        </p>
        {again}
      </div>
    );
  }
  if (suggestion.error) {
    return (
      <Problem error={suggestion.error} retry={suggestion.retry}>
        {suggestion.error.code !== "bad_window" && again}
      </Problem>
    );
  }
  if (!suggestion.data) {
    return (
      <p role="status">{dates.start ? "Checking the area…" : "Enter the day the fire started."}</p>
    );
  }

  const shown = windows ?? suggestion.data;
  const found = windows ? own.data : suggestion.data;
  return (
    <>
      <p role="status">The area is {suggestion.data.area_km2.toFixed(1)} km².</p>
      <section className="group" aria-labelledby="compare">
        <h3 id="compare">Images to compare</h3>
        <WindowPicker windows={shown} onChange={onWindows} />
        {windows && !complete && <p role="status">Fill in all four days.</p>}
        {own.error && <Problem error={own.error} retry={own.retry} />}
        {found && (
          <Advice
            found={found}
            onPre={(pre) => {
              onWindows({ pre, post: shown.post });
            }}
          />
        )}
        {windows && (
          <button
            type="button"
            onClick={() => {
              onWindows(null);
            }}
          >
            Use the suggested days
          </button>
        )}
      </section>
      <StartForm
        job={
          found
            ? {
                geometry: outline,
                fire_start: dates.start,
                pre: shown.pre,
                post: shown.post,
              }
            : null
        }
        onStarted={onStarted}
      />
    </>
  );
}
