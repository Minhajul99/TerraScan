import { answer, Stream } from "../test/api";
import { ApiError } from "./client";
import { followJob } from "./stream";
import { setTokenSource } from "./token";
import type { Job } from "./types";

const job = (status: string) => ({ id: "7", status }) as Job;
const event = (status: string) => `event: job\r\ndata: ${JSON.stringify(job(status))}\r\n\r\n`;

function follow(stop = new AbortController()) {
  const seen: string[] = [];
  const problems: [string, boolean][] = [];
  const done = followJob(
    "7",
    {
      onJob: ({ status }) => seen.push(status),
      onProblem: ({ code }, final) => problems.push([code, final]),
    },
    stop.signal,
    1,
  );
  return { seen, problems, done };
}

afterEach(() => {
  setTokenSource(null);
});

test("reads every status from the stream, also when it is cut anywhere", async () => {
  const text = `${event("queued")}: ping\r\n\r\n${event("running")}${event("succeeded")}`;
  const calls = answer({
    "/jobs/7/events": new Stream(text.slice(0, 40), text.slice(40, 43), text.slice(43)),
  });
  const { seen, problems, done } = follow();
  await done;
  expect(seen).toEqual(["queued", "running", "succeeded"]);
  expect(problems).toEqual([]);
  expect(calls).toHaveLength(1);
});

test("sends the token in a header and never in the address", async () => {
  setTokenSource(() => Promise.resolve("secret"));
  const calls = answer({ "/jobs/7/events": new Stream(event("failed")) });
  await follow().done;
  const [url, init] = jest.mocked(fetch).mock.calls[0] ?? [];
  expect(init?.headers).toMatchObject({ Authorization: "Bearer secret" });
  expect(url).not.toContain("secret");
  expect(calls).toHaveLength(1);
});

test("asks again and again when there is no stream", async () => {
  const statuses = ["queued", "running", "partial"];
  answer({
    "/jobs/7/events": new ApiError("too_many_streams", "Close another live view first."),
    "/jobs/7": () => job(statuses.shift() ?? ""),
  });
  const { seen, problems, done } = follow();
  await done;
  expect(seen).toEqual(["queued", "running", "partial"]);
  expect(problems).toEqual([]);
});

test("goes on after the server was away", async () => {
  let asked = 0;
  answer({
    "/jobs/7/events": new ApiError("internal_error", "Something went wrong."),
    "/jobs/7": () => (++asked < 3 ? new ApiError("internal_error", "No.") : job("succeeded")),
  });
  const { seen, problems, done } = follow();
  await done;
  expect(problems).toEqual([
    ["internal_error", false],
    ["internal_error", false],
  ]);
  expect(seen).toEqual(["succeeded"]);
});

test("stops when the job is not there", async () => {
  const missing = new ApiError("not_found", "There is no such job.");
  const calls = answer({ "/jobs/7/events": missing, "/jobs/7": missing });
  const { problems, done } = follow();
  await done;
  expect(problems).toEqual([["not_found", true]]);
  expect(calls).toHaveLength(2);
});

test("says nothing more after it is stopped", async () => {
  const stop = new AbortController();
  answer({ "/jobs/7/events": new Stream(event("running"), event("succeeded")) });
  const { seen, problems, done } = follow(stop);
  stop.abort();
  await done;
  expect(seen).toEqual([]);
  expect(problems).toEqual([]);
});
