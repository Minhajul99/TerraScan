import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

import { staticWebApp, staticWebAppFile } from "./headers.ts";
import { signInSettings } from "./src/auth/settings.ts";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, import.meta.dirname);
  const settings = staticWebApp(env.VITE_API_URL, signInSettings(env)?.authority);
  return {
    plugins: [react(), staticWebAppFile(settings)],
    // The API allows this address in local (terrascan/api/settings.py), so never another port.
    server: { port: 5173, strictPort: true },
    // The built app with the headers that it has in the cloud.
    preview: { port: 5173, strictPort: true, headers: settings.globalHeaders },
    worker: { format: "es" },
    // MapLibre alone is about 1 MB. This only moves the warning, for what we add ourselves.
    build: {
      chunkSizeWarningLimit: 1500,
      // Only the first page has a script.
      rolldownOptions: { input: ["index.html", "privacy.html", "not-found.html"] },
    },
  };
});
