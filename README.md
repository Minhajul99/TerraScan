# TerraScan

Rapid post-wildfire damage and recovery mapping with satellite data and deep learning.

After a wildfire, communities and agencies need to know quickly what burned and which buildings and roads were affected, often while smoke and danger still block ground checks. TerraScan gives a fast first estimate from satellite data:

- **Burn severity** (unburned, low, moderate, high) from Sentinel-2 optical images, using a U-Net.
- **Early burned area** from Sentinel-1 radar, which sees through smoke and cloud.
- **Exposure:** buildings and roads inside the burned area, reported as "likely affected".
- **Recovery:** vegetation regrowth in the burned area over the following years.

Models are trained on wildfires across Canada and tested on held-out fires in Newfoundland and Labrador. The 2025 Kingston fire is the case study.

TerraScan is a decision-support prototype. It does not replace official damage assessments. At 10 m resolution it can show that a building lies in a severely burned area, but it cannot confirm that a single building was destroyed.

## Status

Early planning. No application code yet.

## Documents

- [Project proposal](docs/terrascan_proposal.pdf)
- [Specification](docs/spec.md)
- [Delivery plan](docs/plan.md)
- [Task list](docs/tasks.md)

## Planned stack

| Area | Technology |
|------|------------|
| Frontend | React, TypeScript, MapLibre GL, Recharts |
| Backend | FastAPI (Python) |
| Database | PostgreSQL + PostGIS (also job queue and tile cache) |
| Geospatial | GDAL, Rasterio, STAC API, TiTiler, COG |
| ML | PyTorch, Segmentation Models PyTorch, scikit-learn, ONNX Runtime |
| MLOps | DVC, MLflow |
| Cloud | Azure Container Apps, Static Web Apps, Database for PostgreSQL, Blob Storage, Entra External ID |
| DevOps | Docker, Terraform, GitHub Actions, GitHub Container Registry |

## Data sources

Sentinel-2 L2A and Sentinel-1 (via Microsoft Planetary Computer), National Burned Area Composite (NBAC), Canadian National Fire Database (CNFDB), ESA WorldCover, OpenStreetMap, and Microsoft Canadian Building Footprints. Each source has its own licence; attribution will be listed on a credits page in the app.
