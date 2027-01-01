import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { reportErrors } from "./errorlog";
import { live } from "./store";
import { takeSeoHome } from "./seoHome";
import { hideSplash, inApp, wireBack } from "./native";
import "@fontsource-variable/inter";
import "./styles.css";
import "./workspace.css";
import "./finish.css";

reportErrors(); // first, so even start-up errors are reported
takeSeoHome(); // before React replaces #root
window.setTimeout(hideSplash, 300); // Android app: fade the launch screen out once the page is up
if (inApp()) {
  document.documentElement.classList.add("in-app"); // app-only polish in styles.css
  wireBack(); // Android back button: close the open sheet, else the previous screen, else leave the app
}

// After a new deploy, an open tab can ask for old file names that no longer exist: reload once to get the new ones.
window.addEventListener("vite:preloadError", (e) => {
  try {
    if (sessionStorage.getItem("fr.reloaded")) return;
    sessionStorage.setItem("fr.reloaded", "1");
  } catch { return; }
  e.preventDefault();
  location.reload();
});
live.connect();

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);

if ("serviceWorker" in navigator && location.hostname !== "localhost") {
  navigator.serviceWorker.register("/sw.js").catch(() => undefined);
}

