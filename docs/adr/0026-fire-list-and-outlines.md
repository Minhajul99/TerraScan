# ADR 0026: Fire list, outlines and drawing

- Status: Accepted. How an area is drawn is replaced by [ADR 0029](0029-drawing-and-map-notes.md).
- Date: 2026-12-24
- Spec: §3 (main flow), §10.1 (area checks), §12 (API)
- Builds on: [ADR 0023](0023-local-pipeline.md), [ADR 0025](0025-frontend-tools-and-basemap.md)

## Context

`GET /fires` sent every outline simplified to about 50 m, because a picked fire becomes the area of a job. With the real catalogue this did not work:

- One request for all of Canada kept the database busy for over 3 minutes. The largest perimeter has 1.08 million points.
- For Newfoundland and Labrador alone the answer was 1.9 MB.
- 119 of 300 detailed fires between 50 and 500 km² still had more than the 5,000 points that a job accepts.

## Decision

**API**

- `GET /fires` sends outlines only for looking at. Their detail is a thousandth of the width of the view. A fire smaller than that is a point. `has_outline` tells whether an outline is known at all.
- `GET /fires/{id}` is new. It sends one outline that a job accepts: valid, at 50 m, and coarser in steps until it has at most 5,000 points. Fires over 500 km² give `too_large`, and fires known only as a point give `no_outline`.
- The fire catalogue is public data and the same for every user. Both routes need a sign-in, but there is no owner to check.
- The database stops any query of the API after 10 seconds. The answer is then 503 `too_slow`.

**Web app**

- The list shows the fires in the map view, the largest first. A fire without an outline, or over 500 km², is drawn by the user and keeps its name and dates.
- `/windows/suggest` checks the area and region, so the rules live in one place. The app itself only measures the size, to show it while drawing and to refuse areas that are clearly too large.
- Drawing uses `terra-draw` with its MapLibre adapter. Changed by [ADR 0029](0029-drawing-and-map-notes.md).
- Only the ids of fires go to the map. Names are shown by React, which escapes them.

## Measured

Local API with the full catalogue (14,248 fires):

| View | Before | After |
|---|---|---|
| Newfoundland and Labrador | 0.9 s, 1.9 MB | 0.13 s, 80 KB |
| All of Canada | stopped after 3 minutes | 2.3 s, 124 KB |
| One fire with 503,000 points | not possible | 0.7 s, 79 KB |

## Alternatives considered

- **Store simplified outlines in the table:** faster still. Rejected for now: a migration and a second copy to keep up to date.
- **Vector tiles for the fires:** scales best. Rejected: a new tile route for a list of at most 200.
- **A separate route that checks an area without a date:** the region check could come right after drawing. Rejected: the user needs the date in the next step anyway.
- **`mapbox-gl-draw`:** better known. Rejected: written for Mapbox GL, and used with MapLibre through workarounds.

## Consequences

- The outline in the list and the one of the job differ. The app hides the list when an area is chosen.
- For a drawn area, "outside Canada" shows only after the user enters the start date.
- Drawing needs a mouse or touch screen. With a keyboard, users can pick fires from the list.
