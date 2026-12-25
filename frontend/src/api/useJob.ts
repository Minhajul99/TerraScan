import { useEffect, useEffectEvent, useState } from "react";

import type { ApiError } from "./client";
import { followJob, isFinished } from "./stream";
import type { Job } from "./types";

export interface Followed {
  job: Job | undefined;
  /** Set while the live view does not work. The job itself goes on. */
  problem: ApiError | undefined;
  /** There is no such job, or it is not ours. */
  lost: boolean;
}

interface Found {
  id: string;
  job?: Job;
  problem?: ApiError;
  lost?: boolean;
}

/** Follow one job. null follows nothing. */
export function useJob(id: string | null, onFinished?: () => void): Followed {
  const [found, setFound] = useState<Found>();
  const finished = useEffectEvent(() => onFinished?.());

  useEffect(() => {
    if (id === null) return;
    const stop = new AbortController();
    void followJob(
      id,
      {
        onJob: (job) => {
          setFound({ id, job });
          if (isFinished(job.status)) finished();
        },
        onProblem: (problem, lost) => {
          setFound((now) => ({ ...(now?.id === id ? now : { id }), problem, lost }));
        },
      },
      stop.signal,
    );
    return () => {
      stop.abort();
    };
  }, [id]);

  const current = found?.id === id ? found : undefined;
  return { job: current?.job, problem: current?.problem, lost: current?.lost ?? false };
}
