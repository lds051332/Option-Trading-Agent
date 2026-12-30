import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { LocaleProvider } from "./locale";
import { Router } from "./router";
import { applyHeadIcons } from "./staticMedia";
import "./index.css";
import "./strategies.css";

try {
  if (localStorage.getItem("option-desk:theme") === "dark") document.documentElement.dataset.theme = "dark";
} catch {
  /* Storage may be disabled. */
}
applyHeadIcons();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <LocaleProvider>
      <Router>
        <App />
      </Router>
    </LocaleProvider>
  </StrictMode>,
);
