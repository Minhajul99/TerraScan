# Architecture Decision Records

Each file records one decision: the context, what we chose, what we rejected and why, and the consequences. Format: [template.md](template.md).

Rules:

- Number ADRs in order and never reuse a number.
- Never change the decision in an Accepted ADR. Write a new one that supersedes it.
- A change to the spec that alters a decision must come with an ADR in the same change (see `CLAUDE.md`).

| ADR | Title | Status |
|-----|-------|--------|
| [0001](0001-postgis-database.md) | PostgreSQL 16 + PostGIS as the database | Accepted (PostGIS version superseded by 0014) |
| [0002](0002-postgres-queue-and-cache.md) | PostgreSQL as the job queue and tile cache | Accepted (autoscaling replaced by 0041) |
| [0003](0003-radar-and-optical-sensors.md) | Use both Sentinel-1 radar and Sentinel-2 optical | Accepted |
| [0004](0004-train-across-canada.md) | Train on wildfires across Canada | Accepted |
| [0005](0005-nl-fires-held-out-for-testing.md) | Hold out all NL fires for testing | Accepted |
| [0006](0006-likely-affected-wording.md) | Report buildings as "likely affected", never "destroyed" | Accepted |
| [0007](0007-azure-container-apps.md) | Azure Container Apps for compute, not AKS | Accepted (Terraform superseded by 0035, TiTiler by 0038, scaling by 0041) |
| [0008](0008-onnx-on-cpu.md) | Serve models with ONNX Runtime on CPU | Accepted |
| [0009](0009-sse-for-job-status.md) | Server-Sent Events for live job status | Accepted |
| [0010](0010-tile-grid-and-crs.md) | UTM tile grid and CRS | Accepted |
| [0011](0011-severity-classes-and-label-rule.md) | Severity classes and label rule | Accepted |
| [0012](0012-data-splits.md) | Train, validation and test splits | Accepted |
| [0013](0013-security-baseline.md) | Security baseline | Accepted (changed by 0038 and 0039) |
| [0014](0014-postgis-3-6.md) | Move from PostGIS 3.4 to 3.6 | Accepted |
| [0015](0015-smoke-mask.md) | Find missed smoke by blue reflectance, scene by scene | Accepted |
| [0016](0016-fire-catalogue.md) | Build the fire catalogue from web services, with dates from two sources | Accepted |
| [0017](0017-fire-selection.md) | How fires are chosen for the dataset | Accepted |
| [0018](0018-label-details.md) | Label details: earlier burns, smoke and land cover gaps | Proposed |
| [0019](0019-training-chips.md) | Training chips, split details and statistics | Proposed |
| [0020](0020-evaluation-and-baselines.md) | Evaluation rules and baseline details | Proposed |
| [0021](0021-model-training.md) | Train the U-Nets locally; export and the model gate | Proposed |
| [0022](0022-schema-and-database-roles.md) | Database schema details, roles and the radar composite key | Proposed |
| [0023](0023-local-pipeline.md) | How jobs, workers and caches behave | Proposed (changed by 0038) |
| [0024](0024-exposure-and-recovery.md) | Buildings, roads and recovery in detail | Proposed |
| [0025](0025-frontend-tools-and-basemap.md) | Frontend tools and basemap | Proposed |
| [0026](0026-fire-list-and-outlines.md) | Fire list, outlines and drawing | Proposed |
| [0027](0027-results-in-the-web-app.md) | Results in the web app: photos, explanations and colours | Proposed |
| [0028](0028-map-backgrounds.md) | Plain, street and satellite backgrounds | Proposed |
| [0029](0029-drawing-and-map-notes.md) | Drawing an area, and what the map tells | Proposed |
| [0030](0030-three-dimensional-map.md) | The map in 3D | Proposed |
| [0031](0031-forest-and-property.md) | What burned: forest and property | Proposed |
| [0032](0032-tiles-in-groups-and-stopping.md) | Neighbouring tiles together, and stopping a job | Proposed |
| [0033](0033-recovery-on-the-map.md) | Recovery on the map | Proposed |
| [0034](0034-accounts-and-sign-in.md) | Accounts and sign-in | Proposed |
| [0035](0035-manual-azure-setup-and-identities.md) | Azure set up by hand, and identities instead of keys | Proposed |
| [0036](0036-profile-kept-at-microsoft.md) | The profile page, with names kept at Microsoft | Proposed (changed by 0037) |
| [0037](0037-personal-details.md) | Personal details that a user may add | Proposed |
| [0038](0038-map-tiles-in-the-api.md) | The API draws the map tiles | Proposed |
| [0039](0039-public-addresses-with-firewall.md) | No private network: firewalls and identities instead | Proposed |
| [0040](0040-images-on-ghcr.md) | Public images on GHCR, scanned before the push | Proposed |
| [0041](0041-wake-the-worker-with-a-queue.md) | A note in a storage queue wakes the worker | Proposed |
| [0042](0042-deploy-from-github.md) | GitHub deploys main to Azure, without a password | Proposed |
| [0043](0043-deleting-an-account.md) | Deleting an account | Proposed |
| [0044](0044-public-privacy-policy.md) | A public privacy policy | Proposed |
| [0045](0045-shorter-tile-lease.md) | A tile is reserved for 3 minutes | Proposed |
| [0046](0046-model-check-in-the-ci.md) | The CI checks the registered models | Proposed |
