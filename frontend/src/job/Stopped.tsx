import { Problem } from "../api/Problem";
import type { Job } from "../api/types";
import type { Sender } from "../api/useSend";

interface Props {
  job: Job | undefined;
  sender: Sender<Job>;
  onGoOn: () => void;
}

/** The user stopped a job. The same job again starts with the squares that were ready. */
export function Stopped({ job, sender, onGoOn }: Props) {
  return (
    <div className="card">
      <p className="answer">You stopped this analysis</p>
      <p>
        {job && job.tiles_done > 0
          ? `${String(job.tiles_done)} of ${String(job.tiles_total)} squares were ready. They are kept, so it goes on from there.`
          : "It starts from the beginning when you go on."}
      </p>
      {sender.error && <Problem error={sender.error} retry={onGoOn} />}
      <button type="button" className="main" disabled={sender.sending} onClick={onGoOn}>
        {sender.sending ? "Starting…" : "Go on"}
      </button>
    </div>
  );
}
