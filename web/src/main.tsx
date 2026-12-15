import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { live } from "./store";
import "@fontsource-variable/inter";
import "./styles.css";

live.connect();

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);

if ("serviceWorker" in navigator && location.hostname !== "localhost") {
  navigator.serviceWorker.register("/sw.js").catch(() => undefined);
}
