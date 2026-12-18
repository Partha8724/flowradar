import { useEffect, useState } from "react";
import { apiGet } from "../api";
import { appVersion, compareVersions, inApp } from "../native";

/** Inside the Android app: a small bar when a newer version is published (checked once per start). */
export default function AppUpdate() {
  const [news, setNews] = useState<{ have: string; latest: string; url: string } | null>(null);
  const [hidden, setHidden] = useState(false);
  useEffect(() => {
    if (!inApp()) return;
    (async () => {
      const have = await appVersion();
      const info = await apiGet<{ version: string | null; url: string }>("/api/app").catch(() => null);
      if (have && info?.version && compareVersions(info.version, have) > 0) setNews({ have, latest: info.version, url: info.url });
    })();
  }, []);
  if (!news || hidden) return null;
  return (
    <div className="appupdate" role="status">
      <span><b>FlowRadar {news.latest} is ready.</b> <span className="muted">You have {news.have}.</span></span>
      <a className="btn-white small" href="#/app">See what's new</a>
      <button className="toast-x" onClick={() => setHidden(true)} aria-label="Later">×</button>
    </div>
  );
}
