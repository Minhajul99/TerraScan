# ADR 0030: The map in 3D

- Status: Proposed
- Date: 2026-12-25
- Spec: §15.3 (headers)
- Builds on: [ADR 0025](0025-frontend-tools-and-basemap.md), [ADR 0028](0028-map-backgrounds.md), [ADR 0029](0029-drawing-and-map-notes.md)

## Context

A user asked for a map in 3D. The map could already be tilted, but the ground stayed flat. Hills need a source of heights, and Natural Resources Canada has no heights in a form that MapLibre can read directly.

## Decision

- A **3D** button on every map tilts it by 50 degrees and raises the ground. Tilting by hand raises the ground as well. When the map is flat again, the hills go.
- The heights are **Terrain Tiles** of the open data programme of Amazon Web Services, without a key or an account. For Canada they come from the Canadian Digital Elevation Model.
- Hills are drawn **twice as high** as they are, because the land around most fires in Newfoundland is low. The credits page says so.
- Shade makes the relief visible. It lies under the results, so their colours stay those of the key.
- Drawing, notes and the slider between before and after work in 3D too. The second map of the slider gets the exact camera of the first one.
- Amazon sees the visitor's IP address and which part of the map they look at, but only while the map is tilted. A Playwright test checks that nothing asks their server before that. The privacy page says so.
- The content security policy allows only `https://elevation-tiles-prod.s3.amazonaws.com`, which has the name of the bucket in it. `https://s3.amazonaws.com` would allow the buckets of everybody.

## Compared

One tile at zoom 12, on 25 December 2026:

| | Terrain Tiles (AWS) | Mapterhorn |
|---|---|---|
| Heights near Kingston | -4 to 247 m | -1 to 250 m |
| Heights at Gros Morne | 0 to 806 m | 0 to 802 m |
| Size of the two tiles | 26 and 41 KB | 81 and 92 KB |

## Alternatives considered

- **Mapterhorn:** newer, and finer where Canada has laser scans. Rejected for now: larger tiles, and we found no terms for the use of its server. It has the same format, so changing to it later is one address and one credit.
- **Mapbox or MapTiler:** rejected for the same reason as in ADR 0028, a key that everybody can read.
- **Our own tiles from a Canadian elevation model:** no third server. Rejected for now: a new data set to prepare and host.
- **Buildings in 3D:** rejected. Our building data has no heights, so they would be made up.

## Consequences

- One more company sees the IP address of visitors who use 3D.
- The heights are older than the fires, and are only for looking at. No result uses them.
- Place names are part of the background images, so they lie on the ground and are harder to read in 3D.
- Without the server of Amazon the map tilts but stays flat. Everything else works.
