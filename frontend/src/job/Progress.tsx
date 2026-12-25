import type { Job } from "../api/types";

const STAGES: Record<string, string> = {
  queued: "Waiting for a free place…",
  merging: "Putting the squares together…",
  exposure: "Looking up buildings and roads…",
};

/** How far a job is. The map shows the same squares in the same colours. */
export function Progress({ job }: { job: Job }) {
  const ready = job.tiles_done + job.tiles_failed;
  const running = job.tiles.filter(({ status }) => status === "running").length;
  const groups = [
    { status: "done", title: "Ready", count: job.tiles_done },
    { status: "running", title: "In progress", count: running },
    { status: "waiting", title: "Waiting", count: job.tiles_total - ready - running },
    { status: "failed", title: "Did not work", count: job.tiles_failed },
  ];
  return (
    <>
      <p role="status">
        {STAGES[job.status] ?? `${String(ready)} of ${String(job.tiles_total)} squares are ready.`}
      </p>
      <progress max={job.tiles_total} value={ready} aria-label="Squares that are ready" />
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
    </>
  );
}
