import { useState } from "react";

import { ApiError, type ApiRequest, request } from "./client";

export interface Sender<T> {
  send: (wanted: ApiRequest) => void;
  sending: boolean;
  error: ApiError | undefined;
  data: T | undefined;
}

/** Send something once, when the user asks for it. */
export function useSend<T>(onDone?: (data: T) => void): Sender<T> {
  const [state, setState] = useState<{ sending: boolean; error?: ApiError; data?: T }>({
    sending: false,
  });
  return {
    send: (wanted) => {
      setState({ sending: true });
      request<T>(wanted).then(
        (data) => {
          setState({ sending: false, data });
          onDone?.(data);
        },
        (error: unknown) => {
          if (!(error instanceof ApiError)) throw error;
          setState({ sending: false, error });
        },
      );
    },
    sending: state.sending,
    error: state.error,
    data: state.data,
  };
}
