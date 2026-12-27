import "@fontsource-variable/national-park/wght.css";
import "./styles.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { Gate } from "./auth/Gate";
import { startSession } from "./auth/session";
import { signInSettings } from "./auth/settings";

const settings = signInSettings(import.meta.env);
if (settings) {
  const { microsoft } = await import("./auth/microsoft");
  void startSession(microsoft(settings));
}

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");
createRoot(root).render(
  <StrictMode>
    <Gate />
  </StrictMode>,
);
