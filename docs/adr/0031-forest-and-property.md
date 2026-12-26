# ADR 0031: What burned: forest and property

- Status: Proposed
- Date: 2026-12-25
- Spec: §6.1, §10.4, §10.5, §10.6, §11, §12
- Builds on: [ADR 0006](0006-likely-affected-wording.md), [ADR 0023](0023-local-pipeline.md), [ADR 0024](0024-exposure-and-recovery.md), [ADR 0027](0027-results-in-the-web-app.md)

## Context

A user asked whether the app can show the damage to property and to the forest. The burn map shows one severity for all plants together. The spec (§6.1) says that severity is reported by land type, but this was never built. Buildings were only marked when their tab was open.

## Decision

**Forest and other land**

- The worker already loads ESA WorldCover 2021 to mask water. It now keeps the classes of each tile as `land.tif`.
- The merge counts the area per kind of land and severity class in `land_stats`. Uncertain pixels are counted apart, as in `severity_stats`.
- The merge also writes a `forest` layer: the best-available layer, only where WorldCover has trees (class 10). It uses the same colours.
- `GET /jobs/{id}/severity` gives the areas per kind of land, the most burned first. `land_is_later` is true for a fire in 2021 or earlier. Then the land map can be from after the fire, and burned forest can be missing in it. The app says so.
- Stored tiles without the kind of land are made again when a new job needs them. Their composites come from the cache. `pipeline_version` stays the same, because no composite and no model input changes.

**Property**

- The results start with a card for the forest and one for property. The property card has the buildings and roads that we already counted, and the burned built-up land (class 50). WorldCover covers all of Canada, so there is something to say outside Newfoundland and Labrador too.
- The card says that nobody has checked the buildings themselves. The wording of ADR 0006 stays: "likely affected" and "possibly affected".

**Marks on the map**

- Buildings and roads are marked from the start, and a button hides them. They stay away while the app explains the model, because the photo has to be clear there.
- A likely affected building is a bright hexagon with a core, and a possibly affected one is a smaller, empty white hexagon. Villages can have hundreds of those, so they stay quiet and lie under the bright ones. The shapes differ, so the colour is not the only sign. The bright yellow-green is not a severity colour, and each mark has a dark edge, so it shows on every class and on photos.
- The marks glow and fade for four seconds when they appear, and then stay still. They do not move for people who asked their system for less motion.
- The forest card has 60 cells in the colours of the map, divided like the burned forest. A sentence next to it says the same.

## Alternatives considered

- **Damage per building from free images:** rejected. A pixel of 10 m is about as large as a house, and there are no labels to check it with (ADR 0006).
- **Very sharp images:** they cost money or are for non-commercial use only, and need another model. This stays a non-goal of v1.
- **Land cover from the images before the fire:** it would be right for old fires too. Rejected for now: a new model to train and test.
- **Buildings as columns in 3D:** rejected, because we do not know their heights (ADR 0030).

## Consequences

- Maps from before this change do not show the forest. The user has to map the fire again.
- WorldCover is a model too, and has errors of its own. Young forest can be shrubs in it.
- One more small file per tile, and one more map per job.
