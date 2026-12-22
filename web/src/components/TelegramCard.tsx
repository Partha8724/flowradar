import { useEffect, useState } from "react";
import { getUserToken } from "../api";
import { checkTelegram, telegramAct, useTelegram } from "../telegram";

/** Connect Telegram, so alerts arrive while FlowRadar is closed. */
export default function TelegramCard() {
  const v = useTelegram();
  const [url, setUrl] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { void checkTelegram(); }, []);
  useEffect(() => { // waiting for the person to press Start in Telegram
    if (!url || v?.linked) return;
    const iv = window.setInterval(() => void checkTelegram(), 3000);
    return () => window.clearInterval(iv);
  }, [url, v?.linked]);
  useEffect(() => { if (v?.linked) setUrl(""); }, [v?.linked]);
  if (!v?.ready) return null; // the server has no Telegram bot yet: promise nothing
  const act = async (a: "link" | "summary" | "test" | "unlink", body = {}, done = "") => {
    setBusy(true); setMsg("");
    try { const r = await telegramAct(a, body); if (r.url) setUrl(r.url); setMsg(done); } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <section className="card tgcard">
      <div className="grow">
        <h3>{v.linked ? "Telegram is connected" : "Get alerts when FlowRadar is closed"}</h3>
        <p className="muted small">{v.linked ? "Your alerts arrive in Telegram day and night, even with your phone's browser closed." : "Connect Telegram once. Your alerts then reach you day and night, plus a short market summary each morning. Free."}</p>
        {v.linked && <label className="chk"><input type="checkbox" checked={!!v.summary} disabled={busy} onChange={(e) => act("summary", { on: e.target.checked })} /> Daily summary at 8:30 in the morning, India time (03:00 UTC)</label>}
        {msg && <p className="small" role="status">{msg}</p>}
      </div>
      <div className="row wrap tgbtns">
        {v.linked ? <>
          <button disabled={busy} onClick={() => act("test", {}, "Sent. Look in Telegram.")}>Send a test</button>
          <button disabled={busy} onClick={() => act("unlink", {}, "Disconnected.")}>Disconnect</button>
        </> : !getUserToken() || !v.signed_in ? <a className="btn-white" href="#/signin">Sign in to connect</a>
          : url ? <a className="btn-white" href={url} target="_blank" rel="noreferrer">Open Telegram and press Start</a>
          : <button className="primary" style={{ width: "auto" }} disabled={busy} onClick={() => act("link")}>Connect Telegram</button>}
      </div>
    </section>
  );
}
