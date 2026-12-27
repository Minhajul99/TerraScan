import { defineConfig, devices } from "@playwright/test";

import { SIGN_IN, SIGN_IN_URL } from "./e2e/addresses";

const API = process.env.VITE_API_URL ?? "http://127.0.0.1:8000/api/v1";
// Also when frontend/.env.local has a real sign-in.
const NO_SIGN_IN = { VITE_AUTH_AUTHORITY: "", VITE_AUTH_CLIENT_ID: "", VITE_AUTH_SCOPE: "" };

/**
 * main: the main flow in a real browser, against the real services. Start those first:
 *   docker compose --profile app up -d --build
 * It downloads satellite images, so it is not part of the CI.
 * responsive: the layout at many screen sizes. It needs no services, and the CI runs it.
 * sign-in: accounts, with a stand-in for Microsoft. It needs no services either.
 */
export default defineConfig({
  testDir: "e2e",
  timeout: 18 * 60_000, // images of a few squares, not yet in the cache
  expect: { timeout: 20_000 },
  forbidOnly: true,
  reporter: "list",
  use: {
    ...devices["Desktop Chrome"],
    // An installed browser, such as "msedge", instead of the one that Playwright downloads.
    ...(process.env.E2E_BROWSER ? { channel: process.env.E2E_BROWSER } : {}),
    baseURL: "http://127.0.0.1:5173",
    viewport: { width: 1400, height: 900 },
    screenshot: "only-on-failure",
    // The map needs WebGL, also on a machine without a graphics card.
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
  webServer: [
    {
      // The built app, with the security headers that it has in the cloud.
      command: "npm run build && npm run preview -- --host 127.0.0.1",
      url: "http://127.0.0.1:5173",
      env: { ...NO_SIGN_IN, VITE_API_URL: API },
      reuseExistingServer: false,
    },
    {
      // The same with a sign-in, in a folder and at a port of its own. Vite expects only one
      // preview of a project, so this one has to say that it is meant to be the second.
      command:
        "npx vite build --outDir dist-sign-in && npx vite preview --outDir dist-sign-in --port 5174 --bypass-lock",
      url: SIGN_IN_URL,
      env: { ...SIGN_IN, VITE_API_URL: API },
      reuseExistingServer: false,
    },
  ],
});
