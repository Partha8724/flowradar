import { useState } from "react";
import { live } from "../store";

export default function Login() {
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
  return (
    <div className="loginwrap">
      <form className="card loginbox" onSubmit={submit}>
        <img src="/icon.svg" alt="" width={48} height={48} />
        <h2>FlowRadar</h2>
        <p className="muted small">Enter the password from your server's settings (APP_PASSWORD).</p>
        <input type="password" autoFocus placeholder="Password" value={pw} onChange={(e) => { setPw(e.target.value); setErr(null); }} />
        {err && <div className="down small">{err}</div>}
        <button className="primary" disabled={busy}>{busy ? "Checking…" : "Log in"}</button>
      </form>
    </div>
  );
}
