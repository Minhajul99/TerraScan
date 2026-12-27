import { staticWebApp } from "../headers";

const MAPS = [
  "https://maps-cartes.services.geo.ca",
  "https://tiles.maps.eox.at",
  "https://elevation-tiles-prod.s3.amazonaws.com",
];

function policy(apiUrl?: string, signInUrl?: string): Map<string, string[]> {
  const text = staticWebApp(apiUrl, signInUrl).globalHeaders["Content-Security-Policy"] ?? "";
  return new Map(
    text.split("; ").map((rule) => {
      const [name = "", ...sources] = rule.split(" ");
      return [name, sources];
    }),
  );
}

test("lets the page reach the API and the background maps, and nothing else", () => {
  const rules = policy("https://api.example.ca/api/v1");
  const hosts = [...MAPS, "https://api.example.ca"];
  expect(rules.get("connect-src")).toEqual(["'self'", "data:", ...hosts]);
  expect(rules.get("img-src")).toEqual(["'self'", "data:", ...hosts]);
  expect(rules.get("default-src")).toEqual(["'none'"]);
  expect(rules.get("script-src")).toEqual(["'self'"]);
  expect(rules.get("frame-ancestors")).toEqual(["'none'"]);
});

test.each([undefined, "/api/v1"])("needs no address for an API on the same server (%s)", (url) => {
  expect(policy(url).get("connect-src")).toEqual(["'self'", "data:", ...MAPS]);
  expect(JSON.stringify(staticWebApp(url))).not.toContain("API_ORIGIN");
});

test("lets the page reach the sign-in and the profile at Microsoft, and only that", () => {
  const rules = policy("/api/v1", "https://terrascan.ciamlogin.com/1111");
  const hosts = ["'self'", "data:", ...MAPS];
  expect(rules.get("connect-src")).toEqual([
    ...hosts,
    "https://terrascan.ciamlogin.com",
    "https://graph.microsoft.com",
  ]);
  expect(rules.get("img-src")).toEqual(hosts);
  expect(rules.get("script-src")).toEqual(["'self'"]);
  expect(JSON.stringify(staticWebApp("/api/v1"))).not.toMatch(/SIGN_IN_ORIGIN|graph/);
});

test("sends the headers of the spec (§15.3)", () => {
  expect(staticWebApp("/api/v1").globalHeaders).toMatchObject({
    "Strict-Transport-Security": expect.stringContaining("max-age=") as string,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
  });
});
