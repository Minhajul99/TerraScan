# ADR 0007: Azure Container Apps for compute, not AKS

- Status: Accepted. The use of Terraform is superseded by [ADR 0035](0035-manual-azure-setup-and-identities.md). The use of TiTiler is replaced by [ADR 0038](0038-map-tiles-in-the-api.md). How the workers scale is replaced by [ADR 0041](0041-wake-the-worker-with-a-queue.md).
- Date: 2026-12-15
- Spec: §10.3 (workers), §15.6 (identity), §15.9 (not exposed)

## Context

TerraScan runs four kinds of containers: the API, the tile workers, TiTiler and the explain worker. Requirements:

- Workers scale with queue length, and down to zero when idle, to keep cost low.
- Hard limits: min 0 and max 2 replicas per app.
- Managed identity for Blob and PostgreSQL. Internal-only ingress for TiTiler and explain.
- One developer runs the whole system, so operations must be simple.

## Decision

Use **Azure Container Apps** for all services.

- One Container Apps environment with: `api` (public ingress), `worker` (no ingress), `titiler` (internal), `explain` (internal).
- Workers scale with a KEDA PostgreSQL scaler on the count of claimable `job_tiles` rows (ADR 0002).
- Min replicas 0 and max 2 for every app.
- Images come from GitHub Container Registry. Terraform defines everything.

## Alternatives considered

- **Azure Kubernetes Service (AKS):** full Kubernetes control. Rejected: a cluster to patch and secure, nodes that cost money even when idle, and far more setup for one worker type.
- **Azure Functions:** serverless. Rejected: execution time limits and memory caps don't fit raster tile processing, and the GDAL and ONNX dependencies are heavy.
- **Azure Container Instances or a single VM:** simple. Rejected: no built-in queue-based autoscaling or scale to zero, and more manual operations.

## Consequences

- No cluster to manage. Scale to zero keeps idle cost near zero, apart from the database.
- Cold start: the first job after an idle period waits while a worker starts (tens of seconds). This is acceptable for the NFRs.
- We depend on Container Apps' feature set (KEDA scalers, internal ingress, managed identity). Revisit if we need more than it offers, such as GPUs for serving.
