import { readFileSync } from "node:fs";

import type { Plugin } from "vite";

const FILE = "staticwebapp.config.json";
const PROFILE = "https://graph.microsoft.com"; // names, at Microsoft (ADR 0036)

export interface StaticWebApp {
  globalHeaders: Record<string, string>;
  responseOverrides: Record<string, { rewrite: string }>;
  routes: unknown[];
}

/**
 * The settings of Azure Static Web Apps (spec §15.3), with the addresses of the API, the
 * sign-in and the profile in the content security policy. An API on the same server is 'self' already.
 */
export function staticWebApp(apiUrl?: string, signInUrl?: string): StaticWebApp {
  const api = apiUrl && !apiUrl.startsWith("/") ? new URL(apiUrl).origin : "";
  const signIn = signInUrl ? new URL(signInUrl).origin : "";
  const template = readFileSync(new URL(FILE, import.meta.url), "utf8");
  return JSON.parse(
    template
      .replaceAll(" API_ORIGIN", api && ` ${api}`)
      .replaceAll(" SIGN_IN_ORIGIN", signIn && ` ${signIn} ${PROFILE}`),
  ) as StaticWebApp;
}

/** Puts the settings next to index.html in the build. */
export function staticWebAppFile(settings: StaticWebApp): Plugin {
  return {
    name: "static-web-app",
    apply: "build",
    generateBundle() {
      this.emitFile({ type: "asset", fileName: FILE, source: JSON.stringify(settings, null, 2) });
    },
  };
}
