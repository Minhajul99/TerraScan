# ADR 0033: Recovery on the map

- Status: Proposed
- Date: 2026-12-26
- Spec: §8.4, §10.5, §10.6, §11, §12
- Builds on: [ADR 0024](0024-exposure-and-recovery.md), [ADR 0027](0027-results-in-the-web-app.md)

## Context

The recovery was only a chart. While it ran, and also when it was ready, the map showed nothing about it. So a user could not see where the plants came back.

## Decision

- Each tile and summer now also stores the NBR of its burned pixels. When all tiles are ready, the worker draws one map for each summer: `recovery-{year}.tif`.
- A map has four classes. They compare the NBR of a pixel with the mean NBR of the unburned control forest in the same summer:

| Class | Share of the control forest | Colour |
|---|---|---|
| Hardly any green | under 0.3 | `#8a5a44` |
| Some green | 0.3 to 0.6 | `#d9b45b` |
| Mostly green | 0.6 to 0.9 | `#8fc05a` |
| Like the forest nearby | 0.9 and more | `#1d7d4f` |

- This is the recovery index of §8.4 for a pixel instead of for a class, so the map and the chart tell the same story. The steps are ours. They are not from a publication, and nobody has checked them on the ground.
- A summer without enough control forest gets no map, for the same reason that it gets no index. Pixels without a clear view, and unburned ones, are empty.
- `GET /jobs/{id}/recovery` lists the maps with their legend. The tiles have a route of their own, which checks the owner of the recovery job, like all map tiles.
- The app shows the last summer first, with a button for each one. While the recovery runs, the map shows its squares. A square is pale while some of its summers are missing.
- A recovery from before this change has no maps. The app says so and offers to make it again.

## Alternatives considered

- **A smooth colour scale:** more detail. Rejected: a click could not say in words what a place is, and small differences between summers are mostly noise.
- **NDVI:** better known. Rejected: it goes back to its old level in one or two years, when grass and shrubs cover the ground (ADR 0024).
- **Change from one summer to the next:** interesting, but harder to read. It can be added later from the same files.

## Consequences

- One more small file for each tile and summer, and one map for each summer.
- "Like the forest nearby" is about how green the ground looks to the satellite. It does not mean that the trees are back. Shrubs can look the same.
