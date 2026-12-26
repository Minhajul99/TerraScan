import { type Background, BACKGROUNDS, basemap, showBackground, withBackground } from "./basemap";

const sources = Object.values(basemap.sources);

function visible(background: Background): string[] {
  return withBackground(basemap, background)
    .layers.filter(({ layout }) => layout?.visibility !== "none")
    .map(({ id }) => id);
}

test("takes tiles only from Natural Resources Canada and EOX, over https", () => {
  const urls = sources.flatMap((s) => (s.type === "raster" ? (s.tiles ?? []) : []));
  expect(new Set(urls.map((url) => new URL(url).origin))).toEqual(
    new Set(["https://maps-cartes.services.geo.ca", "https://tiles.maps.eox.at"]),
  );
});

test("credits the sources, as their licences ask", () => {
  const credits = JSON.stringify(sources);
  expect(credits).toContain("Natural Resources Canada");
  expect(credits).toContain("Open Government Licence");
  expect(credits).toContain("EOX IT Services GmbH");
  expect(credits).toContain("Contains modified Copernicus Sentinel data 2024");
});

test("shows one background at a time, always with the place names", () => {
  expect(BACKGROUNDS.map(({ name }) => visible(name))).toEqual([
    ["street", "names"],
    ["land", "names"],
    ["satellite", "names"],
  ]);
});

test("changes the background of a map", () => {
  const setLayoutProperty = jest.fn();
  showBackground({ setLayoutProperty } as never, "satellite");
  expect(setLayoutProperty.mock.calls).toEqual([
    ["street", "visibility", "none"],
    ["land", "visibility", "none"],
    ["satellite", "visibility", "visible"],
  ]);
});
