import { useState } from "react";

/** On phone browsers (not inside the app): a small, dismissable "Get the Android app" bar. */
export default function AppBanner() {
  const inApp = typeof window !== "undefined" && (window as unknown as { Capacitor?: unknown }).Capacitor !== undefined;
  const android = typeof navigator !== "undefined" && /Android/i.test(navigator.userAgent);
  const [hidden, setHidden] = useState(() => {
    try { return localStorage.getItem("fr.appBanner") === "x"; } catch { return false; }
  });
  if (inApp || !android || hidden) return null;
  const close = () => { try { localStorage.setItem("fr.appBanner", "x"); } catch { /* ignore */ } setHidden(true); };
  return (
    <div className="appbanner" role="note">
      <span><b>FlowRadar for Android</b> <span className="muted">Live order flow and alerts in an app.</span></span>
      <a className="btn-white small" href="#/app">Get the app</a>
      <button className="toast-x" onClick={close} aria-label="Hide">×</button>
    </div>
  );
}
