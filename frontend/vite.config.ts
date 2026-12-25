import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

import { staticWebApp, staticWebAppFile } from "./headers.ts";

export default defineConfig(({ mode }) => {
  const settings = staticWebApp(loadEnv(mode, import.meta.dirname).VITE_API_URL);
  return {
    plugins: [react(), staticWebAppFile(settings)],
    // The API allows this address in local (terrascan/api/settings.py), so never another port.
    server: { port: 5173, strictPort: true },
    // The built app with the headers that it has in the cloud.
    preview: { port: 5173, strictPort: true, headers: settings.globalHeaders },
    worker: { format: "es" },
    // MapLibre alone is about 1 MB. This only moves the warning, for what we add ourselves.
    build: { chunkSizeWarningLimit: 1500 },
  };
});
