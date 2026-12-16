import { useEffect, useState } from "react";
import { apiUrl, live } from "../store";

export default function Login({ compact = false, onDone }: { compact?: boolean; onDone?: () => void }) {
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [needCode, setNeedCode] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    fetch(apiUrl("/api/auth")).then((r) => r.json()).then((a) => setNeedCode(!!a.code)).catch(() => undefined);
  }, []);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pw) {
      setErr("Enter your password");
      return;
    }
    if (needCode && !/^\d{6}$/.test(code)) {
      setErr("Enter the 6-digit code from your authenticator app");
      return;
    }
    setBusy(true);
    const e2 = await live.login(pw, code);
    setErr(e2);
    setBusy(false);
    if (!e2) onDone?.();
  };
  const form = (
      <form className={`card loginbox ${compact ? "compact" : ""}`} onSubmit={submit}>
        {!compact && <img src="/icon.svg" alt="" width={48} height={48} />}
        <h2>{compact ? "Owner login" : "FlowRadar"}</h2>
        <p className="muted small">{compact ? "For the owner of this FlowRadar server." : "Enter the password from your server's settings (APP_PASSWORD)."}</p>
        <input type="password" autoFocus autoComplete="current-password" aria-label="Password" placeholder="Password" value={pw} onChange={(e) => { setPw(e.target.value); setErr(null); }} />
        {needCode && (
          <input inputMode="numeric" autoComplete="one-time-code" aria-label="6-digit code" placeholder="6-digit code" maxLength={6} value={code}
            onChange={(e) => { setCode(e.target.value.replace(/\D/g, "")); setErr(null); }} />
        )}
        {err && <div className="down small">{err}</div>}
        <button className="primary" disabled={busy}>{busy ? "Checking…" : "Log in"}</button>
      </form>
  );
  return compact ? form : <div className="loginwrap">{form}</div>;
}
