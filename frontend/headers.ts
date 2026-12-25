import { readFileSync } from "node:fs";

import type { Plugin } from "vite";

const FILE = "staticwebapp.config.json";

export interface StaticWebApp {
  globalHeaders: Record<string, string>;
  routes: unknown[];
}

/**
 * The settings of Azure Static Web Apps (spec §15.3), with the address of the API in the content
 * security policy. An API on the same server is 'self' already.
 */
export function staticWebApp(apiUrl: string | undefined): StaticWebApp {
  const origin = apiUrl && !apiUrl.startsWith("/") ? new URL(apiUrl).origin : "";
  const template = readFileSync(new URL(FILE, import.meta.url), "utf8");
  return JSON.parse(template.replaceAll(" API_ORIGIN", origin && ` ${origin}`)) as StaticWebApp;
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
