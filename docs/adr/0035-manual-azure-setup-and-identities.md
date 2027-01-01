# ADR 0035: Azure set up by hand, and identities instead of keys

- Status: Accepted. The open question on map tiles is answered by [ADR 0038](0038-map-tiles-in-the-api.md).
- Date: 2026-12-27
- Spec: §2, §10.6, §15.4, §15.6, §15.7, §15.10
- Replaces: the use of Terraform in [ADR 0007](0007-azure-container-apps.md). Its choice of Container Apps stays.
- Builds on: [ADR 0013](0013-security-baseline.md), [ADR 0022](0022-schema-and-database-roles.md)

## Context

ADR 0007 says that Terraform defines everything in Azure. The owner wants to set it up by hand in the portal. There is only one environment.

The code could only use files in a folder and a database with a password. The spec allows neither account keys nor database passwords in the cloud (§15.6). Container Apps cannot mount Blob Storage as a folder.

## Decision

**Setup**

- Azure is set up by hand in the portal. There is no Terraform and no Terraform state.
- Every setting that matters for security is written down in `docs/cloud.md` while it is made (T-8.1), with a way to check it. This list takes the place of the Terraform plan in the reviews.

**Who we are in Azure** (`terrascan/identity.py`)

- An app uses its managed identity. A developer uses their own `az login`. Nothing else is accepted, also not a client secret in the environment. So we do not use `DefaultAzureCredential`, which tries many ways.

**Files** (`terrascan/pipeline/storage.py` and `blob.py`)

- `TERRASCAN_STORAGE_URL` is the address of a container. Without it, files are in the folder `TERRASCAN_STORAGE_DIR` as before. The layout of §10.6 is the same in both.
- Only `https://<account>.blob.core.windows.net/<container>` is accepted, because our token is sent there. An address with a signature (SAS) is refused.
- Files are downloaded and uploaded whole. A file appears in the container only when its upload is complete, so readers never see half of one.
- A model is kept in the temporary folder of the container app, and its sha256 is checked at every start of a process.

**Database** (`terrascan/db/engine.py`)

- For a server of Azure, the URL has a name and no password. Each new connection gets a token of the identity as its password. A URL with a password is refused.
- These connections always use `sslmode=verify-full`, whatever the URL says. No other server ever gets a token.
- `python -m terrascan.db.logins` makes the logins of the API and the worker there too. The names in their URLs are the names of the managed identities.
- Both apps also refuse to work as a member of `azure_pg_admin`. The admin of an Azure server is not a superuser, so the old check would have missed it.

## Alternatives considered

- **Terraform, as planned:** repeatable, and a plan that can be reviewed. Rejected by the owner for this project. It can be added later, because Terraform can import what exists.
- **Let GDAL read Blob directly (`/vsiaz/`):** it reads only the parts it needs. Rejected: GDAL can use the identity of a virtual machine, but not the one of a container app.
- **Azure Files as a mounted folder:** no change in the code. Rejected: the mount needs an account key.
- **A password for the database, as a Container Apps secret:** simpler. Rejected in ADR 0013.

## Consequences

- A mistake in the portal is not caught by a review of code. The checks in `docs/cloud.md` have to be repeated before the app is public (T-9.7).
- TiTiler cannot read the files in the cloud, because it uses GDAL and has the same problem with the identity. So the API draws the map tiles ([ADR 0038](0038-map-tiles-in-the-api.md)).
- The explain service needs access to Blob Storage in the cloud, and an identity that can only read. On a developer's machine it still has no network.
- Reading a small part of a raster downloads all of it. This only concerns the recovery, which reads the result of its fire.
- The migrations also run as an admin who is not a superuser. That was open in ADR 0022. It was tried on PostgreSQL 16 with the rights that Azure documents, and then on the server in Azure.
- Blob Storage was tried with Microsoft's emulator. The login with an identity can only be tried in Azure, where it works (T-8.5).
