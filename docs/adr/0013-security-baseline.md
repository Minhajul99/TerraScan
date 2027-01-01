# ADR 0013: Security baseline

- Status: Accepted. The use of TiTiler is replaced by [ADR 0038](0038-map-tiles-in-the-api.md). Rule 5 is changed for the database by [ADR 0039](0039-public-addresses-with-firewall.md). The privacy policy is public too ([ADR 0044](0044-public-privacy-policy.md)). Users may add personal details of their own ([ADR 0037](0037-personal-details.md)).
- Date: 2026-12-19
- Spec: §15 (security), §12 (API and limits), §10.4 (caches)
- Related: [ADR 0006](0006-likely-affected-wording.md) (wording), [ADR 0007](0007-azure-container-apps.md) (hosting), [ADR 0009](0009-sse-for-job-status.md) (SSE)

## Context

TerraScan is a public repo that will run as a public web app on a student budget. Four things make security more than a formality:

- **The output is sensitive.** A map of likely-affected buildings, made during an evacuation, could point someone to empty homes. It could also be read as an official damage list.
- **Compute costs money.** Each job starts satellite downloads and model runs. Job spam or a leaked cloud credential turns directly into a bill.
- **The app reads files and URLs through GDAL and TiTiler.** Both can open remote URLs and local paths, so a user-supplied path could reach internal services or files.
- **Model files can run code.** Pickle-based formats execute code when loaded.

The project is built by a very small team. Rules must be simple, and tests or CI should check them wherever possible, because there is nobody to review everything by hand.

## Decision

Spec §15 is the security baseline for v1. It applies from the first line of code in each milestone, not only at the M9 review. **A rule in §15 may only be relaxed by a new ADR.**

The decisions behind the rules:

1. **Deny by default.** Every route needs a valid Entra External ID JWT, except `/health`, `/ready` and the credits page. `AUTH_DISABLED=true` works only when `ENV=local`. Anywhere else the app refuses to start.
2. **Owner-scoped data.** Every owned resource is loaded by `(id, user_id)`, and anyone else gets 404. The answer is 404 and not 403, so it doesn't confirm that the ID exists.
3. **Affected-asset results are private.** Only the job owner can see them. There is no public or anonymous view, and no addresses, names or other personal data are stored.
4. **User input never becomes a path, URL or SQL text.** The API maps `(job_id, layer)` to a fixed blob path after the ownership check. SQL uses bound parameters only.
5. **Only the API and the static frontend are public.** TiTiler, the database, MLflow and the explain worker have no public ingress.
6. **No long-lived cloud credentials.** Apps use managed identity for Blob and PostgreSQL. CI uses GitHub OIDC, scoped to the TerraScan resource group. Tokens, `Authorization` headers and SAS URLs are never logged, and tokens never go in URLs.
7. **Least privilege in the database.** There are three roles (`terrascan_migrate`, `terrascan_api`, `terrascan_worker`), and no app connects as admin.
8. **Verify before loading.** Model files are checked against their recorded sha256. `torch.load` always uses `weights_only=True`. Pickle and joblib files are loaded only from our own Blob, after the hash check.
9. **Limits before compute.** Rate, daily and size limits (§12, §15.3) are checked before any work is queued.
10. **Pinned supply chain.** Lock files are committed, Actions are pinned to a commit SHA with minimal `permissions:`, and dependencies and secrets are scanned in CI. High or critical findings fail the build unless `docs/security/waivers.md` has a waiver with an expiry date.

### How each rule is checked

| Rules | Check | Task |
|-------|-------|------|
| 1 | Startup guard test, JWT validation tests | T-5.3 |
| 2, 3 | IDOR test for every owned route | T-5.15, T-6.4 |
| 3 | Wording test on the API schema and UI strings (ADR 0006) | T-6.8 |
| 4 | Layer proxy that checks the owner, with TiTiler on the internal network | T-5.12 |
| 5 | Terraform plan shows no public Blob, database or TiTiler | T-8.7, T-9.7 |
| 6 | gitleaks (hook and CI), GitHub push protection, log redaction | T-0.9, T-5.14, T-8.5, T-8.6 |
| 7 | Roles created in the Alembic migrations | T-5.1 |
| 8 | sha256 check in the model loader | T-5.9 |
| 9 | Rate and daily limits, body limit | T-5.13, T-5.14 |
| 10 | Dependabot, `pip-audit`, `npm audit`, Trivy | T-0.10, T-9.6 |

T-9.7 reviews the whole baseline against spec §15.10 and runs a ZAP scan.

## Alternatives considered

- **Add security at the end (M9 only):** faster early progress. Rejected: ownership checks, database roles and network layout are expensive to add later, and a missed route leaks data.
- **Public read-only results with unguessable links:** easy sharing, no login. Rejected: links get forwarded and indexed, and likely-affected buildings must not be public.
- **Return 403 for another user's resource:** clearer for API clients. Rejected: it confirms that the resource exists.
- **Our own username and password login:** no dependency on Entra. Rejected: password storage, resets and MFA are easy to get wrong, and a managed provider already does them.
- **Public TiTiler with signed URLs:** fewer hops and faster tiles. Rejected: TiTiler opens any URL it is given, so one mistake in the signing exposes internal services. The proxy keeps a single ownership check.
- **Storage account keys or a service-principal secret in CI:** simpler to set up. Rejected: they are long-lived, easy to leak from a public repo, and give broad access.
- **PostgreSQL row-level security for ownership:** the database enforces it even if a query is wrong. Rejected for v1: it needs a per-request user setting on pooled connections. Owner-scoped queries with IDOR tests cover the same risk. It can be added later as a second layer.

## Consequences

- Every new owned route needs an IDOR test, and every new setting needs a safe default.
- Map tiles pass through the API, which adds a hop and some load. If tile latency misses the target in §13, tune the proxy. Do not expose TiTiler.
- Users cannot share results in v1. Sharing needs a new ADR that covers who may see likely-affected buildings.
- Local development needs `ENV=local` and its own `.env`.
- Dependency updates and waivers take regular time. An expired waiver fails the build, which is intended.

Risks that remain:

- **Shared caches.** `composites` and `tile_results` are shared between users. They hold only tile data, no user or asset data. But a fully cached job returns 200 instead of 202 (§12), so a user can learn that someone has already run the same tiles and windows. This is accepted for v1, because it doesn't show who or why.
- **The owner can still misuse or over-read a result.** Wording, the disclaimer and private access reduce this risk, but do not remove it.
- **Limits are per account.** Someone with many accounts can still use up the global daily limit. That caps the cost, but blocks other users for the day.

Revisit this ADR before adding sharing, a public API, organisation accounts, or real personal data.
