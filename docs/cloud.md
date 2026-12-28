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
| Images (T-8.2), then Container Apps (T-8.3) | Next |

## Identities

| Identity | Files | Database |
|---|---|---|
| `id-terrascan-api` | Storage Blob Data Reader | member of `terrascan_api` |
| `id-terrascan-worker` | Storage Blob Data Contributor | member of `terrascan_worker` |
| `id-terrascan-explain` | Storage Blob Data Reader | none |

The roles are given on the container `terrascan`, not on the whole account.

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
| Public network access | Selected networks: the developer. All networks once the container apps exist ([ADR 0039](adr/0039-public-addresses-with-firewall.md)) | Security + networking > Networking |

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
| Firewall | The developer, and the outbound addresses of the container apps. Nothing else. |
| Allow public access from any Azure service | Off |
| Server parameter `azure.extensions` | `POSTGIS` |
| Server parameter `require_secure_transport` | `on` |

**Check:** the list under Networking has no range that starts with `0.0.0.0`. From a network that is not on the list, a connection must fail.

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
