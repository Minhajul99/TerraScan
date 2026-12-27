import { API_URL } from "../apiUrl";
import { ApiError, apiError, request } from "./client";
import { authHeaders } from "./token";
import type { Job } from "./types";

const AGAIN_MS = 5000;
// Asking again cannot help with these.
const FINAL = new Set(["not_found", "unauthorised"]);

export function isFinished(status: string): boolean {
  return ["succeeded", "partial", "failed", "cancelled"].includes(status);
}

/**
 * The live status of a job (ADR 0009). It is read with fetch, because the browser's own
 * EventSource cannot send the token in a header.
 */
export async function* jobEvents(id: string, signal: AbortSignal): AsyncGenerator<Job> {
  const answer = await fetch(`${API_URL}/jobs/${id}/events`, {
    headers: { Accept: "text/event-stream", ...(await authHeaders()) },
    signal,
  });
  if (!answer.ok || !answer.body) throw apiError(await answer.json().catch(() => null));
  const reader = answer.body.getReader();
  const decoder = new TextDecoder();
  let rest = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      rest += decoder.decode(value, { stream: true });
      const lines = rest.split(/\r\n|\n/);
      rest = lines.pop() ?? "";
      for (const line of lines) {
        // The API sends each status as one data line. Other lines are pings and event names.
        if (line.startsWith("data:")) yield JSON.parse(line.slice(5)) as Job;
      }
    }
  } finally {
    void reader.cancel().catch(() => undefined);
  }
}

interface Listeners {
  onJob: (job: Job) => void;
  /** The live view stopped. It goes on trying unless final is true. */
  onProblem: (error: ApiError, final: boolean) => void;
}

/** Follow a job until it is finished: the stream first, and asking every 5 seconds without it. */
export async function followJob(
  id: string,
  { onJob, onProblem }: Listeners,
  signal: AbortSignal,
  againMs = AGAIN_MS,
): Promise<void> {
  // Nothing may be reported after we stop. It can happen during every await.
  const stopped = () => signal.aborted;
  while (!stopped()) {
    try {
      for await (const job of jobEvents(id, signal)) {
        if (stopped()) return;
        onJob(job);
        if (isFinished(job.status)) return;
      }
    } catch {
      // Whatever went wrong with the stream, a plain request tells more.
    }
    if (stopped()) return;
    try {
      const job = await request<Job>({ path: `/jobs/${id}` }, signal);
      if (stopped()) return;
      onJob(job);
      if (isFinished(job.status)) return;
    } catch (error) {
      if (!(error instanceof ApiError)) return; // stopped
      const final = FINAL.has(error.code);
      onProblem(error, final);
      if (final) return;
    }
    await new Promise((resolve) => setTimeout(resolve, againMs));
  }
}
