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
| Deployment from GitHub (T-8.6) | Works. The first one was on 2026-12-28 |
| Dashboard | Created |

## Identities

| Identity | Files | Queue `wake` | Database |
|---|---|---|---|
| `id-terrascan-api` | Storage Blob Data Reader | Storage Queue Data Message Sender | member of `terrascan_api` |
| `id-terrascan-worker` | Storage Blob Data Contributor | Storage Queue Data Message Processor | member of `terrascan_worker` |
| `id-terrascan-explain` | Storage Blob Data Reader | none | none |

The roles are given on the container `terrascan` and on the queue `wake`, not on the whole account. None of these identities has a role on the container `training`. `id-terrascan-ci` has only that one, see below.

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
| Soft delete for files and containers | 7 days, as the privacy policy says | Data management > Data protection |
| Containers `terrascan` and `training` | Private | Data storage > Containers |
| Public network access | All networks ([ADR 0039](adr/0039-public-addresses-with-firewall.md)). So keys and anonymous access must stay off. | Security + networking > Networking |

**Check:** open `https://<account>.blob.core.windows.net/terrascan?restype=container&comp=list` in a private window. It must show an error and no list of files. Do the same with `training`.

### Training data

The container `training` holds the second copy of the training tiles and models (`dvc/`, 16.6 GB in the tier Cool) and of MLflow (`mlflow/`). Two have a role on it, on this container alone: the developer (Storage Blob Data Contributor) and `id-terrascan-ci` (Storage Blob Data Reader).

In a fresh clone, with the packages of `requirements-ml.txt`:

```
az login
dvc remote modify --local azure account_name <account>
dvc pull
```

`dvc push` uploads new data after a `dvc add`. MLflow is not in DVC, so copy `data/mlflow` by hand after new training runs, while none is running.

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

**Check:** the list under Networking has no range that starts with `0.0.0.0`, and every rule has the same start and end address. The rules `apps-` are the same as `outboundIpAddresses` in the JSON view of the API. From a network that is not on the list, a connection must fail. To try it without another network, remove the developer's rule, try to connect, and add the same rule back.

## Container Apps

| Setting | Value |
|---|---|
| Environment | `env-terrascan`, only the Consumption profile, no zone redundancy, no own network, logs to `log-terrascan` |
| Image | From GHCR, by its digest. The tag `commit` of each app says which commit it is. |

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
| Data retention | 30 days, as the privacy policy says |

## Dashboard

The workbook `TerraScan` in the resource group shows jobs, tiles, warnings, running copies, the load of the database, the size of the logs, and how much of the free CPU limit the worker has used. It reads our logs and the metrics of Azure. It does not show the length of the queue or the age of the newest image (spec §14), because these are not in the logs.

It is made from `config/dashboard.json`. To change it, change that file, replace `RESOURCE_GROUP` by the resource ID of the group and `DATABASE_SERVER` by the name of the server, and paste the result into the workbook: Edit > Advanced Editor. The subscription needs the resource provider `Microsoft.Insights`.

## Static Web App

| Setting | Value |
|---|---|
| Plan | Free |
| Source | Other |

The deployment token can replace the website. It is a secret. The workflow asks for it each time, so it is not in GitHub.

## Deployment from GitHub

[ADR 0042](adr/0042-deploy-from-github.md) says why.

| Where | Setting | Value |
|---|---|---|
| Azure | Identity | `id-terrascan-deploy`, used by no app |
| Azure | Its federated credential | This repository with the environment `production`, audience `api://AzureADTokenExchange`. The subject has the numbers of the owner and the repository. |
| Azure | Its only role, on the resource group | `TerraScan deploy`, our own role with six actions and no data actions |
| GitHub | Environment `production` | Only the branch `main`. Secrets: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`. They are no passwords, but hidden in the logs. |
| GitHub | Variables | `VITE_API_URL` and the three `VITE_AUTH_` values of `frontend/.env.example` |
| GitHub | Ruleset `main` | No deletion and no force push |

**Check:** in GitHub, the repository has no secrets except those of the environments `production` and `models`. In Azure, each identity has one role and one federated credential.

### Model check in the CI

[ADR 0046](adr/0046-model-check-in-the-ci.md) says why.

| Where | Setting | Value |
|---|---|---|
| Azure | Identity | `id-terrascan-ci`, used by no app |
| Azure | Its federated credential | This repository with the environment `models`, audience `api://AzureADTokenExchange` |
| Azure | Its only role, on the container `training` | Storage Blob Data Reader |
| GitHub | Environment `models` | Only the branch `main`. Secrets: `AZURE_CLIENT_ID` (of `id-terrascan-ci`), `AZURE_TENANT_ID`, `TRAINING_URL` (`https://<account>.blob.core.windows.net/training`) |

### Going back and changing the database

**To go back:** Actions > Deploy > Run workflow, with the 40 characters of an older commit of `main`.

**When a commit changes the database:** the deployment stops. Set `TERRASCAN_DATABASE_URL` to the database in Azure, run `alembic upgrade head`, and start the workflow by hand with the box for the database ticked.

## Google app

It lets people sign in with Google ([ADR 0034](adr/0034-accounts-and-sign-in.md)). It is in the Google Cloud console, under Google Auth Platform. `WEBSITE` is the address of the Static Web App.

| Setting | Value | Where |
|---|---|---|
| App name | `TerraScan` | Branding |
| User support email | An address that everybody may see. Google offers only addresses that belong to the project. | Branding |
| Logo | None. With a logo, Google has to verify the app first ([ADR 0044](adr/0044-public-privacy-policy.md)). | Branding |
| Application home page | `https://WEBSITE` | Branding |
| Application privacy policy link | `https://WEBSITE/privacy` | Branding |
| Authorized domains | `ciamlogin.com`, `microsoftonline.com`, and `WEBSITE` | Branding |
| User type | External | Audience |
| Publishing status | In production | Audience |
| Scopes | Only `openid`, `email` and `profile` | Data Access |

**Check:** in a private window, sign in with a Google account that is not in the list of test users. Google shows no warning about an app that is not verified.

## Deleted accounts

Look for them at least every 30 days ([ADR 0043](adr/0043-deleting-an-account.md)). The app has already deleted everything else.

1. Open the Microsoft Entra admin center, in the directory for sign-in.
2. Go to Users, and search for `Deleted account`.
3. Select these users, choose Delete, and confirm. Microsoft removes them for good after another 30 days.

**Check:** the log of the worker has no `could not remove the files`.

## Cost

- A budget of 5 CAD per month sends an email at 50%, 80% and 100%. It does not stop anything.
- The free account ends 30 days after signing up, around 2027-01-26. The portal shows the exact day. Then Azure turns everything off, unless the owner has moved to pay-as-you-go before: Subscriptions > the subscription > Upgrade.
- Until that move, the spending limit prevents every bill. Pay-as-you-go has no spending limit, so only the limits of the app hold the cost down: 20 maps per day for all users together, and one copy of each app.
- The database (B1ms, 32 GB) is free until 12 months after the account was created. After that its CPU alone costs about 19 CAD per month, which is more than the budget.
- One map kept the worker awake for 7 minutes. The free CPU limit is enough for about 210 such maps per month. With 20 maps on every day it lasts for about 11 days, and then the worker costs money. The owner accepted this on 2026-12-29 (gate G5).
- From 2026-12-27 to 2026-12-29 everything together cost less than 0.01 CAD, and used about 9% of the free CPU limit, mostly for tests and deployments.
