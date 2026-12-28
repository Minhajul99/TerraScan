import { API_URL } from "../apiUrl";
import { authHeaders, tokenRefused } from "./token";

export interface ApiRequest {
  path: string;
  /** Makes it a POST. */
  body?: unknown;
}

/** An error with a message that the user can read. The codes are those of the API (spec §12). */
export class ApiError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

function unreachable(): ApiError {
  return new ApiError(
    "unreachable",
    "The TerraScan server does not answer. Check your connection and try again.",
  );
}

export function apiError(data: unknown): ApiError {
  const error = (data as { error?: { code?: unknown; message?: unknown } } | null)?.error;
  return typeof error?.code === "string" && typeof error.message === "string"
    ? new ApiError(error.code, error.message)
    : unreachable();
}

export async function request<T>({ path, body }: ApiRequest, signal?: AbortSignal): Promise<T> {
  const signedIn = await authHeaders();
  let ok: boolean;
  let data: unknown;
  try {
    const answer = await fetch(API_URL + path, {
      ...(body === undefined ? {} : { method: "POST", body: JSON.stringify(body) }),
      headers: {
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        ...signedIn,
      },
      ...(signal ? { signal } : {}),
    });
    ok = answer.ok;
    data = answer.status === 204 ? undefined : await answer.json(); // 204 has no content
  } catch (error) {
    if (signal?.aborted) throw error;
    throw unreachable();
  }
  if (ok) return data as T;
  const error = apiError(data);
  if (error.code === "unauthorised") tokenRefused();
  throw error;
}
