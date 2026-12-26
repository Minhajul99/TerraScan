# ADR 0029: Drawing an area, and what the map tells

- Status: Proposed
- Date: 2026-12-25
- Spec: §3 (main flow), §10.1 (area checks)
- Builds on: [ADR 0025](0025-frontend-tools-and-basemap.md)
- Changes: the drawing library of [ADR 0026](0026-fire-list-and-outlines.md) and the first background of [ADR 0028](0028-map-backgrounds.md)

## Context

A user tried the map and found three problems:

- Drawing had no clear instructions. The next step was not visible, and mistakes could not be corrected.
- After drawing an area, the app said nothing about it until a date was entered.
- The map itself told little. It had no names of fires, no answer to a click, and a pale background.

## Decision

**Drawing**

- The user chooses a box (two clicks) or a free shape (any number of corners).
- A bar on the map always says what to do next. It has Undo, Start again and Finish.
- Corners can be dragged. Nothing is used before the user chooses "Use this area", and the user can come back to change it.
- An area that is too large, or whose lines cross, is explained at once and cannot be used.
- We draw with the markers of MapLibre and a small module of our own, `frontend/src/area/sketch.ts`. `terra-draw` and its adapter are removed.

**About the area**

- Size, width, height, length of the edge and centre show while drawing, and stay at the top of the next step. The API replaces the size with the exact one and adds the number of map squares.
- Known fires at that place are listed. One click takes over their dates. This uses `GET /fires` with the box around the area, so the API did not change.

**The map**

- A fire shows its name, date and size under the mouse, and is marked in the list. Pointing at the list marks it on the map.
- In the results, a click shows the class of the ground, which satellite saw it, and the building or road there, with the same "likely" and "possibly affected" wording as the tables.
- The class is read from the colour of the map tile, so the note always agrees with the map. There is no new route.
- **Street** is the first background, because roads and places help to find the burned area. Plain is still there.

## Alternatives considered

- **Keep `terra-draw`:** it can draw boxes and polygons too. Rejected: undo, live instructions, dragging and a drawing that survives the next step would all need our own code around it. The module has just over 100 lines and is tested without a map.
- **A route that returns the class at a point:** cleaner than reading a colour. Rejected for now: it needs TiTiler's point answers, limits and tests, for the same result.

## Consequences

- Two packages less.
- The note depends on the exact colours of the legend. A change to lossy tiles, such as JPEG, would break it.
- Known fires are found by the box around the area, so a fire just next to it can be listed as well.
- Drawing still needs a mouse or a touch screen.
