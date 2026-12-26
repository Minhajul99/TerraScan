import { useEffect, useState } from "react";

import { ApiError, type ApiRequest, request } from "./client";

const BUSY_MS = 5000; // the API counts requests over the last minute, so there is room again soon

interface Finished<T> {
  key: string;
  data?: T;
  error?: ApiError;
}

export interface ApiState<T> {
  /** The answer to this request, not to an earlier one. */
  data: T | undefined;
  /** The last answer to any request, to keep showing something while the next one loads. */
  latest: T | undefined;
  error: ApiError | undefined;
  loading: boolean;
  retry: () => void;
}

/**
 * Ask the API whenever the request changes. null asks nothing. With a delay it waits until the
 * request stays the same for that long, for example while the user types a date. After too many
 * requests it waits and asks again by itself.
 */
export function useApi<T>(wanted: ApiRequest | null, delayMs = 0): ApiState<T> {
  const [attempt, setAttempt] = useState(0);
  const [latest, setLatest] = useState<T>();
  const [finished, setFinished] = useState<Finished<T>>();
  const asked = wanted && JSON.stringify(wanted);
  const key = asked && `${String(attempt)} ${asked}`;

  useEffect(() => {
    if (!key || !asked) return;
    const abort = new AbortController();
    const ask = () => {
      request<T>(JSON.parse(asked) as ApiRequest, abort.signal).then(
        (data) => {
          if (abort.signal.aborted) return;
          setLatest(data);
          setFinished({ key, data });
        },
        (error: unknown) => {
          if (abort.signal.aborted) return;
          if (!(error instanceof ApiError)) throw error;
          if (error.code === "rate_limit") timer = setTimeout(ask, BUSY_MS);
          else setFinished({ key, error });
        },
      );
    };
    let timer = setTimeout(ask, delayMs);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [key, asked, delayMs]);

  const current = finished && finished.key === key ? finished : undefined;
  return {
    data: current?.data,
    latest,
    error: current?.error,
    loading: key !== null && !current,
    retry: () => {
      setAttempt((n) => n + 1);
    },
  };
}
