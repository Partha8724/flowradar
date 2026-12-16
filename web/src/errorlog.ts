import { apiUrl } from "./store";

/** Sends uncaught browser errors to the server log (a few per minute at most), so problems show up in Render's logs. */
export function reportErrors() {
  let sent = 0;
  const seen = new Set<string>();
  const send = (kind: string, message: string, where = "") => {
    const key = kind + message + where;
    if (sent >= 5 || seen.has(key)) return;
    seen.add(key);
    sent++;
    window.setTimeout(() => { sent = Math.max(0, sent - 1); }, 60_000);
    try {
      fetch(apiUrl("/api/clientlog"), {
        method: "POST", headers: { "Content-Type": "application/json" }, keepalive: true,
        body: JSON.stringify({ kind, message: message.slice(0, 300), where: where.slice(0, 200), page: location.hash.slice(0, 80) }),
      }).catch(() => undefined);
    } catch {
      /* never let error reporting cause an error */
    }
  };
  window.addEventListener("error", (e) => send("error", String(e.message || e.error || "error"), `${e.filename ?? ""}:${e.lineno ?? ""}`));
  window.addEventListener("unhandledrejection", (e) => {
    const r = e.reason as { message?: string; stack?: string } | string | undefined;
    send("promise", typeof r === "string" ? r : r?.message ?? "unhandled rejection", typeof r === "object" ? (r?.stack ?? "").split("\n")[1] ?? "" : "");
  });
}
