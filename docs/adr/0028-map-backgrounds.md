# ADR 0028: Plain, street and satellite backgrounds

- Status: Accepted. The first background is changed by [ADR 0029](0029-drawing-and-map-notes.md).
- Date: 2026-12-24
- Spec: §15.3 (headers)
- Builds on: [ADR 0025](0025-frontend-tools-and-basemap.md), [ADR 0027](0027-results-in-the-web-app.md)

## Context

The map had one background, pale and almost grey. Users want to see roads and houses, or the ground itself. Natural Resources Canada has no satellite images among its background maps, so those need a second server.

## Decision

The user chooses one of three backgrounds, in every step. Results, outlines and place names stay on top.

- **Plain:** as before. The severity colours are easiest to read on it. It was the first choice until [ADR 0029](0029-drawing-and-map-notes.md).
- **Street:** the same tiles of Natural Resources Canada in their own colours. No new server.
- **Satellite 2024:** Sentinel-2 cloudless 2024 of EOX IT Services, without a key. The year is in the name, because later fires are not in the images.

EOX sees the visitor's IP address and which part of the map they look at, but only while Satellite is chosen. A Playwright test checks that nothing asks their server before that. The privacy page says so.

The choice is kept until the page is loaded again. Nothing is stored in the browser.

## Alternatives considered

- **Esri World Imagery, Mapbox or MapTiler:** sharper, with single houses. Rejected: a key that everybody can read in the browser, and an account with limits.
- **Sentinel-2 cloudless 2016:** older posts of EOX give it a licence that allows commercial use. Rejected: clouds and haze near Kingston, and images that are ten years old.
- **Only our own photos from before and after the fire:** no new server. They exist only for finished jobs, and only for the squares of the job.

## Consequences

- The images are under CC BY-NC-SA 4.0. **TerraScan must stay non-commercial, or buy a licence from EOX, or drop this background.**
- The content security policy also allows `https://tiles.maps.eox.at`.
- EOX gives no guarantee and limits heavy use. Then this background stays empty, and the others still work.
- Pixels are 10 m: roads and villages are visible, single houses are not.
