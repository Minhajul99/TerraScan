import { Problem } from "../api/Problem";
import type { Job } from "../api/types";
import { useSend } from "../api/useSend";

const STAGES: Record<string, string> = {
  queued: "Waiting for a free place…",
  merging: "Putting the squares together…",
  exposure: "Looking up buildings and roads…",
};

/** How far a job is, and a way to stop it. The map shows the same squares in the same colours. */
export function Progress({ job }: { job: Job }) {
  const stopping = useSend<Job>();
  const stop = () => {
    stopping.send({ path: `/jobs/${job.id}/cancel`, body: {} });
  };
  // Until the live view brings the news.
  const stopped = stopping.sending || stopping.data !== undefined;
  const summers = new Set(job.tiles.map(({ year }) => year)).size;
  const ready = job.tiles_done + job.tiles_failed;
  const running = job.tiles.filter(({ status }) => status === "running").length;
  const groups = [
    { status: "done", title: "Ready", count: job.tiles_done },
    { status: "running", title: "In progress", count: running },
    { status: "waiting", title: "Waiting", count: job.tiles_total - ready - running },
    { status: "failed", title: "Did not work", count: job.tiles_failed },
  ];
  return (
    <div className="card progress">
      <p role="status" className="answer">
        {STAGES[job.status] ??
          `${String(ready)} of ${String(job.tiles_total)} squares ${ready === 1 ? "is" : "are"} finished`}
      </p>
      <progress max={job.tiles_total} value={ready} aria-label="Squares that are finished" />
      <ul className="legend">
        {groups
          .filter(({ status, count }) => count > 0 || status !== "failed")
          .map(({ status, title, count }) => (
            <li key={status}>
              <span className={`swatch ${status}`} aria-hidden />
              {title}: {count}
            </li>
          ))}
      </ul>
      {summers > 1 && (
        <p className="hint">
          Each square counts once for each of the {summers} summers. On the map, a pale square still
          misses some of them.
        </p>
      )}
      <p className="hint">You can close the page and open the same address later.</p>
      {stopping.error && <Problem error={stopping.error} retry={stop} />}
      <button type="button" className="stop" disabled={stopped} onClick={stop}>
        <span className="stop-sign" aria-hidden />
        {stopped ? "Stopping…" : "Stop"}
      </button>
    </div>
  );
}
