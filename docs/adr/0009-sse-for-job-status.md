# ADR 0009: Server-Sent Events for live job status

- Status: Accepted. The web app reads the stream with its own code instead of a package ([ADR 0027](0027-results-in-the-web-app.md)).
- Date: 2026-12-15
- Spec: §12 (API), §15.3 (tokens never in URLs)

## Context

While a job runs, the UI shows live progress: tiles done, failed and remaining, then the final status. Updates only flow from server to browser. The browser sends nothing back on that channel. Jobs last from seconds (cached) to a few minutes.

The JWT must never be put in a URL (spec §15.3), because URLs end up in logs. The browser's built-in `EventSource` cannot send an `Authorization` header.

## Decision

Use **Server-Sent Events (SSE)** on `GET /jobs/{id}/events`, with **polling as a fallback**.

- The frontend uses a **fetch-based SSE client**, so the JWT goes in the `Authorization` header.
- Event types: `progress`, `status`, `done`.
- If the stream fails, the UI falls back to polling `GET /jobs/{id}` every few seconds.
- The endpoint checks ownership like every other job route (404 for non-owners).

## Alternatives considered

- **WebSockets:** two-way, widely used. Rejected: we only need one-way updates. WebSockets add connection state, a different auth flow and more proxy configuration.
- **Polling only:** simplest. Rejected as the main path: slower updates and more requests per job. Kept as the fallback.
- **Native `EventSource`:** simplest SSE client. Rejected: it cannot send headers, so the token would have to go in the URL.

## Consequences

- Plain HTTP, easy to test, and works through Container Apps ingress.
- One extra frontend dependency (a fetch-based SSE client).
- Long-lived connections count against API replicas. At ≤ 10 concurrent jobs this is fine. Revisit if concurrency grows a lot.
