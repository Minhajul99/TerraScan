# Azure settings and their checks

Azure is set up by hand in the portal ([ADR 0035](adr/0035-manual-azure-setup-and-identities.md)). This page lists every setting that matters for security or cost, and how to check it. Repeat the checks after each change in the portal, and before the app is public (T-9.7).

This repository is public. Never write a subscription or tenant ID, an IP address, a key or a token here.

Everything is in the resource group `rg-terrascan`, in the directory of the subscription. The directory for sign-in is another one ([ADR 0034](adr/0034-accounts-and-sign-in.md)).

| Part | State |
|---|---|
| Identities, storage, Log Analytics, Static Web App | Created |
| Budget alert | Created |
| Database, its tables and the logins of the API and the worker | Created |
| Models, fires, buildings and roads | Loaded |
| Images on GHCR | Public |
| Container Apps environment, the API and the explain service | Created |
| Worker and the queue that wakes it | Created, and tried with a real job on 2026-12-28 |

## Identities

| Identity | Files | Queue `wake` | Database |
|---|---|---|---|
| `id-terrascan-api` | Storage Blob Data Reader | Storage Queue Data Message Sender | member of `terrascan_api` |
| `id-terrascan-worker` | Storage Blob Data Contributor | Storage Queue Data Message Processor | member of `terrascan_worker` |
| `id-terrascan-explain` | Storage Blob Data Reader | none | none |

The roles are given on the container `terrascan` and on the queue `wake`, not on the whole account.

**Check:** Storage account > Containers > `terrascan` > Access Control (IAM) > Role assignments. The API and explain must not be under Contributor.

## Storage account

| Setting | Value | Where to check |
|---|---|---|
| Redundancy | LRS | Overview |
| Allow storage account key access | Disabled | Settings > Configuration |
| Blob anonymous access | Disabled | Settings > Configuration |
| Secure transfer | Enabled | Settings > Configuration |
| Minimum TLS version | 1.2 | Settings > Configuration |
| Default to Microsoft Entra authorization | Enabled | Settings > Configuration |
| Container `terrascan` | Private | Data storage > Containers |
| Public network access | All networks ([ADR 0039](adr/0039-public-addresses-with-firewall.md)). So keys and anonymous access must stay off. | Security + networking > Networking |

**Check:** open `https://<account>.blob.core.windows.net/terrascan?restype=container&comp=list` in a private window. It must show an error and no list of files.

## Database

| Setting | Value |
|---|---|
| Version | PostgreSQL 16 |
| Size | Burstable B1ms, 32 GB, storage autogrow off |
| High availability | Disabled |
| Backup | 7 days, locally redundant |
| Authentication | Microsoft Entra only |
| Connectivity | Public access (allowed IP addresses) |
| Firewall | The developer, and one rule `apps-<address>` for each outbound address of the container apps. Nothing else. |
| Allow public access from any Azure service | Off |
| Server parameter `azure.extensions` | `POSTGIS` |
| Server parameter `require_secure_transport` | `on` |

**Check:** the list under Networking has no range that starts with `0.0.0.0`, and every rule has the same start and end address. The rules `apps-` are the same as `outboundIpAddresses` in the JSON view of the API. From a network that is not on the list, a connection must fail.

## Container Apps

| Setting | Value |
|---|---|
| Environment | `env-terrascan`, only the Consumption profile, no zone redundancy, no own network, logs to `log-terrascan` |
| Image | From GHCR, with the commit as the tag (T-8.6 changes this to the digest) |

| App | Ingress | Identity | Copies | Size |
|---|---|---|---|---|
| `terrascan-api` | From anywhere, port 8000, no HTTP | `id-terrascan-api` | 0 to 1 | 0.5 CPU, 1 GB |
| `terrascan-explain` | Only from inside the environment, port 8001 | `id-terrascan-explain` | 0 to 1 | 1 CPU, 2 GB |
| `terrascan-worker` | None | `id-terrascan-worker` | 0 to 1 | 2 CPU, 4 GB |

The settings of the API are environment variables. None is a secret, and `AUTH_DISABLED` is not among them. The limits per user are counted in memory, so there must not be more than one copy.

The worker starts with `python -m terrascan.worker` and has `TERRASCAN_WORKER_SLOTS=2`. The API and the worker both have `TERRASCAN_WAKE_QUEUE_URL`. The scale rule of the worker ([ADR 0041](adr/0041-wake-the-worker-with-a-queue.md)) cannot be made in the portal, because it logs in with an identity:

```json
{"name": "wake", "custom": {
  "type": "azure-queue",
  "identity": "<resource ID of id-terrascan-worker>",
  "metadata": {"accountName": "<account>", "queueName": "wake", "queueLength": "1", "queueLengthStrategy": "visibleonly"}}}
```

**Check:** without a running job, the worker has 0 copies after about 6 minutes, and its system log has no `KEDAScalerFailed`.

**Check:** without signing in, `/api/v1/ready` answers 200, `/api/v1/fires` 401, and `/api/v1/docs` and `/api/v1/openapi.json` 404. An address that starts with `http://` leads to `https://`. The address of the explain service answers 404 from the internet, also for `/health`.

## Log Analytics

| Setting | Value |
|---|---|
| Pricing tier | Pay-as-you-go |
| Daily cap | 0.15 GB, so that a month stays under the free 5 GB |
| Data retention | 30 or 31 days |

## Static Web App

| Setting | Value |
|---|---|
| Plan | Free |
| Source | Other |

The deployment token can replace the website. It is a secret.

## Cost

- A budget of 10 CAD per month sends an email at 50%, 80% and 100%. It does not stop anything.
- The free account ends after 30 days. The services go on only after a move to pay-as-you-go.
- The database (B1ms, 32 GB) is free until 12 months after the account was created.
