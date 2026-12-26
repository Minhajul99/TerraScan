import { useMemo } from "react";

import { isFinished } from "../api/stream";
import type { Job, Recovery, ResultLayer } from "../api/types";
import { type ApiState, useApi } from "../api/useApi";
import { type Followed, useJob } from "../api/useJob";
import { type Sender, useSend } from "../api/useSend";
import type { Square } from "../map/resultLayers";
import { SUMMER } from "../terms";

export interface RecoveryState {
  found: ApiState<Recovery>;
  recovery: Recovery | undefined;
  /** The recovery is a job of its own. */
  running: boolean;
  followed: Followed;
  starting: Sender<Job>;
  start: () => void;
}

/** The recovery of a finished map. Nothing is asked before it is wanted. */
export function useRecovery(jobId: string, wanted: boolean): RecoveryState {
  const path = `/jobs/${jobId}/recovery`;
  const found = useApi<Recovery>(wanted ? { path } : null);
  const starting = useSend<Job>(found.retry);
  // While it is asked again, the last answer stays on the page and on the map.
  const recovery = found.data ?? (found.loading ? found.latest : undefined);
  const running = recovery !== undefined && !isFinished(recovery.status);
  // A stopped one is asked once more, to tell how much of it is ready.
  const wantsJob = running || recovery?.status === "cancelled";
  const followed = useJob(wantsJob ? recovery.job_id : null, () => {
    if (running) found.retry();
  });
  return {
    found,
    recovery,
    running,
    followed,
    starting,
    start: () => {
      starting.send({ path, body: {} });
    },
  };
}

/** One layer for each summer, with the zoom levels of the map that it belongs to. */
export function useSummers(
  recovery: Recovery | undefined,
  like: ResultLayer | undefined,
): ResultLayer[] {
  return useMemo(
    () =>
      (like ? (recovery?.maps ?? []) : []).map(({ year, tiles }) => ({
        name: `${SUMMER}${String(year)}`,
        title: `Recovery ${String(year)}`,
        tiles,
        minzoom: like?.minzoom ?? 0,
        maxzoom: like?.maxzoom ?? 0,
        legend: recovery?.legend ?? [],
      })),
    [recovery, like],
  );
}

/** A recovery works on each square once for each summer. The map has room for one of them. */
export function squaresOfSummers({ tiles }: Job): Square[] {
  const squares = new Map<string, Job["tiles"]>();
  for (const tile of tiles) {
    squares.set(tile.tile_id, [...(squares.get(tile.tile_id) ?? []), tile]);
  }
  return [...squares].map(([tile_id, summers]) => {
    const is = (...names: string[]) => summers.filter(({ status }) => names.includes(status)).length;
    const ended = is("done", "failed");
    const status = is("running")
      ? "running"
      : ended < summers.length
        ? ended
          ? "part"
          : "waiting"
        : is("failed")
          ? "failed"
          : "done";
    return { tile_id, outline: summers[0]?.outline ?? [], status };
  });
}
