# Architecture Decision Records

Each file records one decision: the context, what we chose, what we rejected and why, and the consequences. Format: [template.md](template.md).

Rules:

- Number ADRs in order and never reuse a number.
- Never change the decision in an Accepted ADR. Write a new one that supersedes it.
- A change to the spec that alters a decision must come with an ADR in the same change (see `CLAUDE.md`).

| ADR | Title | Status |
|-----|-------|--------|
| [0001](0001-postgis-database.md) | PostgreSQL 16 + PostGIS as the database | Accepted (PostGIS version superseded by 0014) |
| [0002](0002-postgres-queue-and-cache.md) | PostgreSQL as the job queue and tile cache | Accepted (autoscaling replaced by 0041, lease by 0045) |
| [0003](0003-radar-and-optical-sensors.md) | Use both Sentinel-1 radar and Sentinel-2 optical | Accepted |
| [0004](0004-train-across-canada.md) | Train on wildfires across Canada | Accepted |
| [0005](0005-nl-fires-held-out-for-testing.md) | Hold out all Newfoundland and Labrador fires for testing | Accepted |
| [0006](0006-likely-affected-wording.md) | Report buildings as "likely affected", never "destroyed" | Accepted |
| [0007](0007-azure-container-apps.md) | Azure Container Apps for compute, not AKS | Accepted (Terraform superseded by 0035, TiTiler by 0038, scaling by 0041) |
| [0008](0008-onnx-on-cpu.md) | Serve models with ONNX Runtime on CPU | Accepted (batch size fixed by 0021) |
| [0009](0009-sse-for-job-status.md) | Server-Sent Events for live job status | Accepted (client changed by 0027) |
| [0010](0010-tile-grid-and-crs.md) | UTM tile grid and CRS | Accepted |
| [0011](0011-severity-classes-and-label-rule.md) | Severity classes and label rule | Accepted (rule 1 extended by 0018) |
| [0012](0012-data-splits.md) | Train, validation and test splits | Accepted (details in 0019) |
| [0013](0013-security-baseline.md) | Security baseline | Accepted (changed by 0037, 0038, 0039 and 0044) |
| [0014](0014-postgis-3-6.md) | Move from PostGIS 3.4 to 3.6 | Accepted |
| [0015](0015-smoke-mask.md) | Find missed smoke by blue reflectance, scene by scene | Accepted |
| [0016](0016-fire-catalogue.md) | Build the fire catalogue from web services, with dates from two sources | Accepted |
| [0017](0017-fire-selection.md) | How fires are chosen for the dataset | Accepted |
| [0018](0018-label-details.md) | Label details: earlier burns, smoke and land cover gaps | Accepted |
| [0019](0019-training-chips.md) | Training chips, split details and statistics | Accepted |
| [0020](0020-evaluation-and-baselines.md) | Evaluation rules and baseline details | Accepted |
| [0021](0021-model-training.md) | Training the U-Nets locally, export and the model gate | Accepted (gate also in the CI, 0046) |
| [0022](0022-schema-and-database-roles.md) | Database schema details, roles and the radar composite key | Accepted (rights added by 0023, 0031, 0033, 0037 and 0043) |
| [0023](0023-local-pipeline.md) | How jobs, workers and caches behave | Accepted (changed by 0032, 0038 and 0045) |
| [0024](0024-exposure-and-recovery.md) | Buildings, roads and recovery in detail | Accepted |
| [0025](0025-frontend-tools-and-basemap.md) | Frontend tools and basemap | Accepted |
| [0026](0026-fire-list-and-outlines.md) | Fire list, outlines and drawing | Accepted (drawing replaced by 0029) |
| [0027](0027-results-in-the-web-app.md) | Results in the web app: photos, explanations and colours | Accepted (explain service in Azure: 0035) |
| [0028](0028-map-backgrounds.md) | Plain, street and satellite backgrounds | Accepted (first background changed by 0029) |
| [0029](0029-drawing-and-map-notes.md) | Drawing an area, and what the map tells | Accepted |
| [0030](0030-three-dimensional-map.md) | The map in 3D | Accepted |
| [0031](0031-forest-and-property.md) | What burned: forest and property | Accepted |
| [0032](0032-tiles-in-groups-and-stopping.md) | Neighbouring tiles together, and stopping a job | Accepted |
| [0033](0033-recovery-on-the-map.md) | Recovery on the map | Accepted |
| [0034](0034-accounts-and-sign-in.md) | Accounts and sign-in | Accepted (changed by 0037) |
| [0035](0035-manual-azure-setup-and-identities.md) | Azure set up by hand, and identities instead of keys | Accepted (map tiles: 0038) |
| [0036](0036-profile-kept-at-microsoft.md) | The profile page, with names kept at Microsoft | Accepted (changed by 0037) |
| [0037](0037-personal-details.md) | Personal details that a user may add | Accepted |
| [0038](0038-map-tiles-in-the-api.md) | The API draws the map tiles | Accepted |
| [0039](0039-public-addresses-with-firewall.md) | No private network: firewalls and identities instead | Accepted |
| [0040](0040-images-on-ghcr.md) | Public images on GHCR, scanned before the push | Accepted |
| [0041](0041-wake-the-worker-with-a-queue.md) | A note in a storage queue wakes the worker | Accepted |
| [0042](0042-deploy-from-github.md) | GitHub deploys main to Azure, without a password | Accepted (model check added by 0046) |
| [0043](0043-deleting-an-account.md) | Deleting an account | Accepted |
| [0044](0044-public-privacy-policy.md) | A public privacy policy | Accepted |
| [0045](0045-shorter-tile-lease.md) | A tile is reserved for 3 minutes | Accepted |
| [0046](0046-model-check-in-the-ci.md) | The CI checks the registered models | Accepted |
