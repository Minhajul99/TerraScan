# ADR 0025: Frontend tools and basemap

- Status: Proposed
- Date: 2026-12-24
- Spec: §15.5 (sensitive outputs), §15.8 (supply chain)
- Builds on: [ADR 0009](0009-sse-for-job-status.md), [ADR 0013](0013-security-baseline.md)

## Context

The stack is fixed: React, TypeScript, Vite and MapLibre GL. It does not say which background map to use, and npm packages bring risks of their own: many small dependencies, and scripts that run on install.

## Decision

**Basemap:** the Canada Base Map of Natural Resources Canada, as two tile layers: land (to zoom 15, enlarged above) and English place names. It is free under the Open Government Licence – Canada and needs no key. The credit is always on the map. ADR 0028 adds two other backgrounds.

**Packages**

- `npm ci` from `package-lock.json`, everywhere. `frontend/.npmrc` turns install scripts off.
- New packages are at least a week old, like the Dependabot delay.
- TypeScript stays on 6.0 until `typescript-eslint` supports 7.
- The font (National Park, OFL licence; ADR 0027) is served by us, so no visitor data goes to a font service.

**Checks:** ESLint with the strict type-checked rules, Jest with Testing Library, and a build, in a CI job of their own. `npm audit --audit-level=high` runs in the audit job. In Jest, MapLibre is a stand-in, because Jest has no WebGL. Playwright (T-7.11) covers the real map. Jest uses jsdom 29 through `@jest/environment-jsdom-abstract`, because the jsdom in Jest's own package needs a `parse5` with a high-severity vulnerability.

**Colours:** the severity classes have the strongest colours on the map, and the page never uses them for anything else. The colours of the page are in ADR 0027.

## Alternatives considered

- **OpenStreetMap's own tiles:** more detail. Rejected: their policy asks apps not to depend on them.
- **MapTiler, Mapbox or Esri:** better looking, with imagery. Rejected: a key and an account, with costs that grow with use.
- **Our own vector tiles:** no third party. Rejected for v1: one more dataset to build, store and update.
- **`eslint-plugin-jsx-a11y`:** finds accessibility mistakes. Rejected for now: its last release does not support ESLint 10.

## Consequences

- Visitors' browsers ask a Government of Canada server for map tiles, so it sees their IP address and roughly where they look. The privacy page has to say so (T-7.9).
- The content security policy must allow `https://maps-cartes.services.geo.ca` (T-7.10). MapLibre 6 loads its worker from our own address, so `blob:` is not needed.
- If that server is down, the map has no background. Our own layers do not depend on it.
- Outside Canada the basemap shows little. The project covers Canada only.
