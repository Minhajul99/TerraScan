# Security review

- Date: 2026-12-29
- Task: T-9.7 (spec §15.10, [ADR 0013](../adr/0013-security-baseline.md))
- Reviewed: commit `ef135c7`, the live website and API, and the settings in Azure and GitHub

## Result

**The acceptance list of the spec is met, and no high finding is open.** The review found three smaller problems, and all three are fixed. One check is still open: a connection to the database from a network that is not on its list (T-8.7).

| Spec §15.10 | Result |
|---|---|
| Nobody gets the data of another user | Passed. Every route with an owner is tested with a second user, and every route except `/health` and `/ready` without a token |
| The app does not start with the sign-in switched off | Passed, tests |
| Security scans in the CI | Passed for `ef135c7` |
| Checks of `docs/cloud.md` | Passed: storage, database firewall, identities and their roles, public addresses, logs, GitHub. Not repeated: the Google app (T-8.11) and the list of deleted accounts |
| ZAP baseline scan without high findings | Passed, 0 failures for the website and for the API |
| Wording | Passed, tests |

## What was found and fixed

1. **Unknown addresses of the website showed the error page of Azure.** That page has none of our security headers, and it loads scripts from two other servers. A visitor who mistypes an address would have run them on our address. There is now a page of our own without any script.
2. **"Reasons" pictures had no limit of their own.** The service makes one after the other, and one user could ask 60 times per minute. That could keep all other users waiting, and the service awake. Now each user can only have one request running.
3. **The API did not send two headers.** `Strict-Transport-Security` keeps a browser from ever using http. `Cross-Origin-Resource-Policy` keeps other websites from embedding a map tile. Before, a tile already needed a token, so this is a second lock.

## How it was scanned

- **Baseline, on the live website and API:** ZAP opens the pages like a visitor and looks at the answers. It attacks nothing.
- **Active scan, on one computer:** ZAP attacks every route of the API from its OpenAPI description, with a finished map in the database. This ran against the separate stack of the load tests, never against the website. 119 checks passed and none failed. There was no server error in about 2,850 requests. `/account/delete` was left out, because it would have removed the map.
- The logs of the live apps from the last three days (626 lines) have no token and no signed address.
- The whole Git history (639 commits) has no secret, checked with gitleaks.
- The code was read against spec §15: sign-in, owner checks, SQL, files, logs, model files, and the workflows. A pull request or a fork cannot start a deployment.

The remaining warnings of ZAP need no change:

| Warning | Why it stays |
|---|---|
| Content can be stored by a browser | Only the website itself and its files, which are public |
| Unexpected content type | Map tiles are pictures, and the live progress is a stream |
| `Cross-Origin-Embedder-Policy` is missing | It is for websites that use shared memory. The background maps come from other servers |

## Known and accepted

- **Two accounts can use up the 20 maps of a day.** Then nobody else can make a map until the next day. The limit protects the budget (gate G5).
- **Anybody can keep the API awake** by calling `/health` or `/ready` again and again, without an account. There is never more than one copy, so the cost has an upper limit. It could still use up the free CPU limit. The budget alert would show it.
- **The free trial has a spending limit, pay-as-you-go does not.** After the change, the two points above cost money.
- **`npm audit` reports moderate findings** in tools that only build and test the website. The CI fails from high on.

## Limits

- This is a review by the project itself, not by an independent tester.
- The active scan ran without the sign-in of Microsoft. The checks of the tokens have their own tests.
- The new error page can only be checked on the website, after the deployment.
