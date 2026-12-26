import { lazy, Suspense } from "react";

import { Problem } from "../api/Problem";
import { isFinished } from "../api/stream";
import type { Job, Recovery } from "../api/types";
import { useApi } from "../api/useApi";
import { useJob } from "../api/useJob";
import { useSend } from "../api/useSend";
import { TermTip } from "../Tip";
import type { Colours } from "./colours";
import { Progress } from "./Progress";

// The chart library is a third of the app, and only this needs it.
const RecoveryChart = lazy(() =>
  import("./RecoveryChart").then((chart) => ({ default: chart.RecoveryChart })),
);

/** How the plants came back in the summers after the fire. It is a job of its own. */
export function RecoveryPanel({ jobId, colours }: { jobId: string; colours: Colours }) {
  const path = `/jobs/${jobId}/recovery`;
  const found = useApi<Recovery>({ path });
  const starting = useSend<Job>(found.retry);
  const recovery = found.data;
  const running = recovery && !isFinished(recovery.status) ? recovery.job_id : null;
  const followed = useJob(running, found.retry);
  const start = () => {
    starting.send({ path, body: {} });
  };

  const missing = found.error?.code === "not_found";
  const again = recovery?.status === "failed" || recovery?.status === "partial";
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
      {found.loading && <p role="status">Looking for the recovery…</p>}
      {running && (
        <>
          {followed.job && <Progress job={followed.job} />}
          {followed.problem && <p role="status">{followed.problem.message}</p>}
        </>
      )}
      {recovery?.status === "failed" && (
        <p role="alert">The recovery analysis did not work. Try it again later.</p>
      )}
      {recovery?.status === "partial" && (
        <p>Some images could not be used, so a few numbers cover only part of the area.</p>
      )}
      {recovery && recovery.series.length > 0 && (
        <Suspense fallback={<p role="status">Drawing the chart…</p>}>
          <RecoveryChart series={recovery.series} colours={colours} />
        </Suspense>
      )}
      {starting.error && <Problem error={starting.error} retry={start} />}
      {(missing || again) && starting.error?.code !== "no_summer_yet" && (
        <button type="button" className="main" disabled={starting.sending} onClick={start}>
          {starting.sending ? "Starting…" : "Map the recovery"}
        </button>
      )}
    </>
  );
}
