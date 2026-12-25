import { ApiError } from "../api/client";

export interface Call {
  method: string;
  path: string;
  body?: unknown;
}

/** An event stream that arrives in these pieces and then ends. */
export class Stream {
  readonly pieces: string[];

  constructor(...pieces: string[]) {
    this.pieces = pieces;
  }

  get body() {
    const waiting = this.pieces.map((piece) => new TextEncoder().encode(piece));
    return {
      getReader: () => ({
        read: () => {
          const value = waiting.shift();
          return Promise.resolve({ done: !value, value });
        },
        cancel: () => Promise.resolve(),
      }),
    };
  }
}

type Answers = Record<string, unknown>;

/**
 * Answer requests by path, without the query. An ApiError is sent as the API would send it. A
 * function gives a new answer each time. "POST /jobs" goes before "/jobs".
 */
export function answer(answers: Answers): Call[] {
  const calls: Call[] = [];
  global.fetch = jest.fn((url: string, init?: RequestInit) => {
    const path = url.slice(url.indexOf("/api/v1") + "/api/v1".length);
    const body = typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined;
    const method = init?.method ?? "GET";
    calls.push({ method, path, ...(body === undefined ? {} : { body }) });
    const plain = path.split("?")[0] ?? "";
    const entry = answers[`${method} ${plain}`] ?? answers[plain];
    const found = typeof entry === "function" ? (entry as () => unknown)() : entry;
    if (found === undefined) throw new Error(`no answer for ${path}`);
    const failed = found instanceof ApiError;
    const data = failed ? { error: { code: found.code, message: found.message } } : found;
    return Promise.resolve({
      ok: !failed,
      status: failed ? 422 : 200,
      ...(found instanceof Stream ? { body: found.body } : {}),
      json: () => Promise.resolve(data),
    });
  }) as unknown as typeof fetch;
  return calls;
}
