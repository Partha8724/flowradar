import { useEffect, useState } from "react";
import { ApiError, apiGet, apiPost, getUserToken, setLicense, setUserToken } from "../api";
import { useBilling } from "../components/Billing";

type Mode = "signin" | "signup" | "code" | "forgot" | "reset";
interface Done { ok: boolean; token?: string; license?: string; next?: string; user?: { email: string } }

/** #/signin (sign in, create account, forgot password) and #/me (signed-in account). */
export default function SignIn() {
  const billing = useBilling();
  const [mode, setMode] = useState<Mode>("signin");
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [signedIn, setSignedIn] = useState(!!getUserToken());

  useEffect(() => {
    const on = () => setSignedIn(!!getUserToken());
    window.addEventListener("fr-user", on);
    return () => window.removeEventListener("fr-user", on);
  }, []);

  if (billing && !billing.accounts) return <div className="card loginbox"><p>Accounts are not switched on yet.</p></div>;
  if (signedIn) return <Me />;

  const finish = (j: Done) => {
    if (j.token) {
      setUserToken(j.token);
      if (j.license) setLicense(j.license); // the account's plan unlocks this browser
      else setLicense(""); // an old key from someone else stays out of this account's view
      const next = new URLSearchParams(location.hash.split("?")[1] ?? "").get("next");
      location.hash = next === "trial" ? "#/pricing" : "#/";
    } else if (j.next === "code") {
      setMode(mode === "forgot" ? "reset" : "code");
      setNote(`We sent a 6-digit code to ${email}. It works for 15 minutes. Check spam if you don't see it.`);
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setBusy(true);
    try {
      const path = { signin: "signin", signup: "signup", code: "verify", forgot: "forgot", reset: "reset" }[mode];
      finish(await apiPost<Done>(`/api/user/${path}`, { email, password: pw, code }));
    } catch (e2) {
      setErr((e2 as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  const title = { signin: "Sign in", signup: "Create your free account", code: "Check your email", forgot: "Reset your password", reset: "Choose a new password" }[mode];
  return (
    <div className="loginwrap">
      <form className="card loginbox" onSubmit={submit}>
        <h2>{title}</h2>
        {note && <p className="muted small">{note}</p>}
        {(mode === "signin" || mode === "signup" || mode === "forgot") && (
          <input type="email" autoComplete="email" aria-label="Email" placeholder="Email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        )}
        {(mode === "code" || mode === "reset") && (
          <input inputMode="numeric" autoComplete="one-time-code" aria-label="6-digit code" placeholder="6-digit code" maxLength={6} required
            value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
        )}
        {(mode === "signin" || mode === "signup" || mode === "reset") && (
          <input type="password" autoComplete={mode === "signin" ? "current-password" : "new-password"} aria-label="Password"
            placeholder={mode === "signin" ? "Password" : "Password (at least 10 characters)"} minLength={mode === "signin" ? 1 : 10} required
            value={pw} onChange={(e) => setPw(e.target.value)} />
        )}
        {err && <div className="down small">{err}</div>}
        <button className="primary" disabled={busy}>{busy ? "Please wait…" : { signin: "Sign in", signup: "Create account", code: "Confirm", forgot: "Send code", reset: "Save new password" }[mode]}</button>
        <div className="small muted">
          {mode === "signin" && <><a href="#/signin" onClick={(e) => { e.preventDefault(); setMode("signup"); }}>Create an account</a> · <a href="#/signin" onClick={(e) => { e.preventDefault(); setMode("forgot"); }}>Forgot password?</a></>}
          {mode !== "signin" && <a href="#/signin" onClick={(e) => { e.preventDefault(); setMode("signin"); setNote(null); }}>Back to sign in</a>}
        </div>
      </form>
    </div>
  );
}

function Me() {
  const billing = useBilling();
  const [msg, setMsg] = useState<string | null>(null);
  const [oldPw, setOldPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const out = async (everywhere: boolean) => {
    try { await apiPost("/api/user/signout", { everywhere }); } catch { /* signed out anyway */ }
    setUserToken("");
    setLicense(""); // a shared computer keeps no plan after sign out
    location.hash = "#/";
  };
  useEffect(() => { // pick up a plan bought on another device
    apiGet<Done>("/api/user/me").then((j) => { if (j.license) setLicense(j.license); }).catch(() => undefined);
  }, []);
  return (
    <div className="loginwrap">
      <div className="card loginbox">
        <h2>Your account</h2>
        <p>{billing?.user?.email}</p>
        <p className="small muted">Your plan follows you: sign in on any phone or computer to use it there.</p>
        <button onClick={async () => {
          try { await apiPost("/api/user/link", {}); setMsg("Any plan in this browser is now linked to your account."); } catch (e) { setMsg((e as Error).message); }
        }}>Link this browser's plan to my account</button>
        <form onSubmit={async (e) => {
          e.preventDefault();
          try { await apiPost("/api/user/password", { old: oldPw, new: newPw }); setMsg("Password changed. Other devices were signed out."); setOldPw(""); setNewPw(""); } catch (e2) { setMsg((e2 as Error).message); }
        }}>
          <input type="password" autoComplete="current-password" placeholder="Current password" value={oldPw} onChange={(e) => setOldPw(e.target.value)} />
          <input type="password" autoComplete="new-password" placeholder="New password (at least 10 characters)" value={newPw} onChange={(e) => setNewPw(e.target.value)} />
          <button>Change password</button>
        </form>
        {msg && <p className="small">{msg}</p>}
        <button onClick={() => out(false)}>Sign out</button>
        <button className="small" onClick={() => out(true)}>Sign out on every device</button>
      </div>
    </div>
  );
}
