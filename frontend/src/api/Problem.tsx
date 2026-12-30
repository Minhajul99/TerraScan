import type { ReactNode } from "react";

import type { ApiError } from "./client";

// Asking the same again can only help with these.
const TEMPORARY = new Set([
  "unreachable",
  "rate_limit",
  "too_slow",
  "not_ready",
  "sign_in_unavailable",
  "no_profile", // a new account can need a moment at Microsoft
  "signed_out",
  "no_model",
  "not_started",
  "no_explain",
  "one_at_a_time",
  "too_many_running",
  "internal_error",
]);

interface Props {
  error: ApiError;
  retry: () => void;
  /** What else the user can do. */
  children?: ReactNode;
}

export function Problem({ error, retry, children }: Props) {
  return (
    <div role="alert" className="problem">
      <p>{error.message}</p>
      {TEMPORARY.has(error.code) ? (
        <button type="button" onClick={retry}>
          Try again
        </button>
      ) : (
        children
      )}
    </div>
  );
}
