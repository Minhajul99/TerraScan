# ADR 0038: The API draws the map tiles

- Status: Proposed
- Date: 2026-12-27
- Spec: §10.6, §12, §15.4, §15.9
- Changes: the use of TiTiler in [ADR 0007](0007-azure-container-apps.md), [ADR 0013](0013-security-baseline.md) and [ADR 0023](0023-local-pipeline.md)
- Answers the open question of [ADR 0035](0035-manual-azure-setup-and-identities.md)

## Context

TiTiler drew the map tiles, as a service of its own behind the API. It reads files with GDAL, and GDAL cannot use the identity of a container app. So in the cloud it could not read our private files.

We use only a small part of TiTiler: one file, one picture of 256 pixels, fixed colours.

## Decision

- The API draws the tiles itself with rasterio, which we already use (`terrascan/api/tiles.py`). TiTiler is removed.
- The routes, the owner check, the limits and the answers stay the same. The web app does not change.
- The file still comes only from our own records, after the owner check. It is opened only as a GeoTIFF, from a local path. So GDAL never opens an address.
- Classes are drawn with the nearest pixel, photos with bilinear.
- An API process draws at most 4 tiles at once, so that a map leaves room for other requests.
- The storage is a folder or Azure Blob Storage, with the same settings as the worker (ADR 0035). In Compose the API sees the folder read-only.
- With Blob Storage, a file is downloaded once, whole, into the temporary folder of the container app. This is safe because the files of a finished job never change. The copies take about 500 MB at most. The ones that nobody used for longest go first, but never one of the last minute.

## Alternatives considered

- **Our own image of TiTiler that downloads with the identity:** keeps the drawing out of the public API. Rejected: more code than drawing the tiles, and one more service to run and update.
- **Give TiTiler links with a signature (SAS) for a few minutes:** TiTiler stays as it is. Rejected: the links would be in its logs and in its cache, and it needs a way to the internet.
- **Azure Files as a mounted folder:** rejected in ADR 0035, because it needs an account key.
- **Draw all tiles in advance when a job ends:** fast maps. Rejected: thousands of files per job, and most are never looked at.

## Consequences

- One service less in the cloud and in Compose.
- The public API now opens rasters. ADR 0013 kept that in a service without internet access. The files are only those that our worker wrote, and a test checks that a request cannot choose another one.
- The API needs an identity that can read Blob Storage. It must not be able to write (T-8.3).
- Measured with the largest saved job on a developer's machine: one tile takes 19 ms, and TiTiler took 22 ms. With 16 requests at once, one API process with 2 cores draws 69 tiles per second. TiTiler with 2 processes drew 117.
- The maps are more exact. Compared with the class at the middle of each pixel, up to 0.2% of the pixels differ. With TiTiler it was up to 8%, because it read the reduced copies inside the file.
- The first tile of a layer in the cloud waits for the download. This was not measured yet in Azure.
