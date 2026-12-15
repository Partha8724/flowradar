import { useState } from "react";
import { live } from "../store";

export default function Login({ compact = false }: { compact?: boolean }) {
  const [pw, setPw] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pw) {
      setErr("Enter your password");
      return;
    }
    setBusy(true);
    setErr(await live.login(pw));
    setBusy(false);
  };
  const form = (
      <form className={`card loginbox ${compact ? "compact" : ""}`} onSubmit={submit}>
        {!compact && <img src="/icon.svg" alt="" width={48} height={48} />}
        <h2>{compact ? "Owner login" : "FlowRadar"}</h2>
        <p className="muted small">{compact ? "Trading is only for the owner. Enter your FlowRadar password." : "Enter the password from your server's settings (APP_PASSWORD)."}</p>
        <input type="password" autoFocus placeholder="Password" value={pw} onChange={(e) => { setPw(e.target.value); setErr(null); }} />
        {err && <div className="down small">{err}</div>}
        <button className="primary" disabled={busy}>{busy ? "Checking…" : "Log in"}</button>
      </form>
  );
  return compact ? form : <div className="loginwrap">{form}</div>;
}
