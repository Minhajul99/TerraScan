import { lazy, Suspense } from "react";

import { Problem } from "../api/Problem";
import type { ResultLayer } from "../api/types";
import { SUMMER } from "../terms";
import { TermTip } from "../Tip";
import type { Colours } from "./colours";
import { Progress } from "./Progress";
import { Stopped } from "./Stopped";
import { Swatch } from "./Swatch";
import type { RecoveryState } from "./useRecovery";

// The chart library is a third of the app, and only this needs it.
const RecoveryChart = lazy(() =>
  import("./RecoveryChart").then((chart) => ({ default: chart.RecoveryChart })),
);

interface Props {
  state: RecoveryState;
  colours: Colours;
  summers: ResultLayer[];
  /** The layer that the map shows. */
  shown: string | undefined;
  onShow: (name: string) => void;
}

/** How the plants came back in the summers after the fire. It is a job of its own. */
export function RecoveryPanel({ state, colours, summers, shown, onShow }: Props) {
  const { found, recovery, running, followed, starting, start } = state;
  const missing = found.error?.code === "not_found";
  const ended = recovery?.status === "failed" || recovery?.status === "partial";
  const series = recovery?.series ?? [];
  // From before the recovery was on the map.
  const old =
    !running && summers.length === 0 && series.some((row) => row.recovery_index !== null);
  const can = starting.error?.code !== "no_summer_yet";
  return (
    <>
      <div className="heading">
        <h3>How the plants come back</h3>
        <TermTip term="recovery" />
      </div>
      <p>
        Compares the plants on the burned ground with unburned forest nearby, every summer since the
        fire.
      </p>
      {found.error && !missing && <Problem error={found.error} retry={found.retry} />}
      {found.loading && !recovery && <p role="status">Looking for the recovery…</p>}
      {running && followed.job && <Progress job={followed.job} />}
      {running && followed.problem && <p role="status">{followed.problem.message}</p>}
      {recovery?.status === "cancelled" && (
        <Stopped job={followed.job} sender={starting} onGoOn={start} />
      )}
      {recovery?.status === "failed" && (
        <p role="alert">The recovery analysis did not work. Try it again later.</p>
      )}
      {recovery?.status === "partial" && (
        <p>Some images could not be used, so a few numbers cover only part of the area.</p>
      )}
      {summers.length > 0 && (
        <section aria-labelledby="summers">
          <h4 id="summers">Summer on the map</h4>
          <div className="summers">
            {summers.map(({ name }) => (
              <button
                key={name}
                type="button"
                aria-pressed={name === shown}
                onClick={() => {
                  onShow(name);
                }}
              >
                {name.slice(SUMMER.length)}
              </button>
            ))}
          </div>
          <ul className="legend">
            {summers[0]?.legend.map(({ value, label, colour }) => (
              <li key={value}>
                <Swatch colour={colour} />
                {label}
              </li>
            ))}
          </ul>
        </section>
      )}
      {series.length > 0 && (
        <Suspense fallback={<p role="status">Drawing the chart…</p>}>
          <RecoveryChart series={series} colours={colours} />
        </Suspense>
      )}
      {old && <p>This was made before the recovery could be shown on the map.</p>}
      {recovery?.status !== "cancelled" && starting.error && (
        <Problem error={starting.error} retry={start} />
      )}
      {(missing || ended || old) && can && (
        <button type="button" className="main" disabled={starting.sending} onClick={start}>
          {starting.sending ? "Starting…" : missing ? "Map the recovery" : "Map it again"}
        </button>
      )}
    </>
  );
}
