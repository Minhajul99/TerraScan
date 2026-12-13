# TerraScan

A web platform for satellite land use change detection with deep learning and GIS.

A user draws an area on a map, picks two date windows, and gets a land class map, a change map, and change statistics. A U-Net segmentation model classifies each Sentinel-2 pixel into land classes, including burned areas. Change is found by comparing the two class maps. Large areas are split into tiles on a fixed grid and processed in parallel.

The first use case is Newfoundland and Labrador: wildfire burn scars, forest loss, and coastal change.

## Status

Early planning. No code yet.

## Documents

- [Project proposal](docs/terrascan_proposal.pdf)

## Planned stack

| Area | Technology |
|------|------------|
| Frontend | React, TypeScript, MapLibre or Leaflet |
| Backend | FastAPI (Python) |
| Database | PostgreSQL + PostGIS (also job queue and tile cache) |
| Geospatial | GDAL, Rasterio, STAC API, TiTiler, COG |
| ML | PyTorch, Segmentation Models PyTorch, scikit-learn, ONNX Runtime |
| MLOps | DVC, MLflow |
| Cloud | Azure Container Apps, Static Web Apps, Blob Storage |
| DevOps | Docker, Terraform, GitHub Actions |

## Data sources

Sentinel-2 L2A (via Microsoft Planetary Computer), ESA WorldCover, Land Cover of Canada, OSCD, Canadian National Fire Database, EuroSAT, OpenStreetMap. Each source has its own licence; attribution will be listed on a credits page in the app.
