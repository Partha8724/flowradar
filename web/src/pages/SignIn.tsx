import { useEffect, useState } from "react";
import { ApiError, apiGet, apiPost, getUserToken, setLicense, setUserToken } from "../api";
import { useBilling } from "../components/Billing";
import Candles3D from "../components/Candles3D";

type Mode = "signin" | "signup" | "code" | "forgot" | "reset";
interface Done { ok: boolean; token?: string; license?: string; next?: string; user?: { email: string } }

const modeFromHash = (): Mode => {
  const p = location.hash.replace(/^#\//, "").split("?")[0];
  return p === "signup" ? "signup" : p === "forgot" ? "forgot" : "signin";
};
const nextParam = () => new URLSearchParams(location.hash.split("?")[1] ?? "").get("next") ?? "";
const withNext = (path: string) => (nextParam() ? `${path}?next=${encodeURIComponent(nextParam())}` : path);

/** Where to go after signing in: back to what the visitor was doing (a plan to buy, the trial, a page). */
export function afterSignIn(next: string): string {
  if (next === "trial") return "#/pricing?trial=1";
  if (next.startsWith("buy-")) return `#/pricing?buy=${encodeURIComponent(next.slice(4))}`;
  if (/^[a-z0-9/_-]{1,60}$/i.test(next) && !/^(signin|signup|forgot|me)\b/.test(next)) return `#/${next}`;
  return "#/";
}

/** #/signin, #/signup, #/forgot (and the email-code steps) and #/me (the signed-in account). */
export default function SignIn() {
  const billing = useBilling();
  const [mode, setMode] = useState<Mode>(modeFromHash);
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [show, setShow] = useState(false);
  const [agree, setAgree] = useState(false);
  const [code, setCode] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [wait, setWait] = useState(0); // seconds until "send the code again" works
  const [signedIn, setSignedIn] = useState(!!getUserToken());

  useEffect(() => {
    const on = () => setSignedIn(!!getUserToken());
    const hash = () => { const m = modeFromHash(); setMode((cur) => (cur === "code" || cur === "reset" ? cur : m)); setErr(null); };
    window.addEventListener("fr-user", on);
    window.addEventListener("hashchange", hash);
    return () => { window.removeEventListener("fr-user", on); window.removeEventListener("hashchange", hash); };
  }, []);
  useEffect(() => {
    if (wait <= 0) return;
    const t = window.setTimeout(() => setWait(wait - 1), 1000);
    return () => window.clearTimeout(t);
  }, [wait]);

  if (billing && !billing.accounts) {
    return <AuthShell><div className="authform"><h1>Accounts are not switched on yet</h1><p className="muted">Everything works without an account for now. Your plan is kept in this browser.</p><a className="primary linkbtn" href="#/">Back to FlowRadar</a></div></AuthShell>;
  }
  if (signedIn) return <Me />;

  const finish = (j: Done) => {
    if (j.token) {
      setUserToken(j.token);
      setLicense(j.license ?? ""); // the account's plan unlocks this browser; someone else's old key stays out
      location.hash = afterSignIn(nextParam());
    } else if (j.next === "code") {
      setMode(mode === "forgot" ? "reset" : "code");
      setCode("");
      setWait(60);
      setNote(`We sent a 6-digit code to ${email}. It works for 15 minutes. Check spam if you don't see it.`);
    }
  };

  const send = async (path: string, body: Record<string, string>) => {
    setErr(null);
    setBusy(true);
    try {
      finish(await apiPost<Done>(`/api/user/${path}`, body));
    } catch (e) {
      setErr((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (mode === "signup" && !agree) { setErr("Please accept the Terms and Privacy policy to create an account."); return; }
    const path = { signin: "signin", signup: "signup", code: "verify", forgot: "forgot", reset: "reset" }[mode];
    send(path, { email, password: pw, code });
  };
  const resend = () => send(mode === "reset" ? "forgot" : "signup", { email, password: pw, code: "" });

  const title = { signin: "Welcome back", signup: "Create your free account", code: "Check your email", forgot: "Reset your password", reset: "Choose a new password" }[mode];
  const sub = {
    signin: "Sign in to use your plan on any phone or computer.",
    signup: "Free. Your plan and trial stay with you on every device.",
    code: note ?? "Enter the 6-digit code from your email.",
    forgot: "Enter your email and we'll send you a 6-digit code.",
    reset: note ?? "Enter the code from your email and a new password.",
  }[mode];
  const strength = passwordStrength(pw);
  const newPw = mode === "signup" || mode === "reset";

  return (
    <AuthShell>
      <form className="authform" onSubmit={submit} noValidate>
        {(mode === "signin" || mode === "signup") && (
          <div className="authtabs" role="tablist" aria-label="Sign in or create an account">
            <a role="tab" aria-selected={mode === "signin"} className={mode === "signin" ? "on" : ""} href={withNext("#/signin")}>Sign in</a>
            <a role="tab" aria-selected={mode === "signup"} className={mode === "signup" ? "on" : ""} href={withNext("#/signup")}>Create account</a>
          </div>
        )}
        <h1>{title}</h1>
        <p className="muted">{sub}</p>

        {(mode === "signin" || mode === "signup" || mode === "forgot") && (
          <label className="field">
            <span>Email</span>
            <input type="email" autoComplete="email" inputMode="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value.trim())} placeholder="you@example.com" />
          </label>
        )}
        {(mode === "code" || mode === "reset") && (
          <label className="field">
            <span>6-digit code</span>
            <input className="codeinput" inputMode="numeric" autoComplete="one-time-code" maxLength={6} required autoFocus
              value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} placeholder="••••••" />
          </label>
        )}
        {(mode === "signin" || newPw) && (
          <label className="field">
            <span className="row" style={{ justifyContent: "space-between" }}>
              {mode === "reset" ? "New password" : "Password"}
              {mode === "signin" && <a className="small" href={withNext("#/forgot")}>Forgot password?</a>}
            </span>
            <span className="pwwrap">
              <input type={show ? "text" : "password"} autoComplete={mode === "signin" ? "current-password" : "new-password"} required
                minLength={mode === "signin" ? 1 : 10} value={pw} onChange={(e) => setPw(e.target.value)}
                placeholder={mode === "signin" ? "Your password" : "At least 10 characters"} />
              <button type="button" className="pwshow" onClick={() => setShow(!show)} aria-pressed={show} aria-label={show ? "Hide password" : "Show password"}>{show ? "Hide" : "Show"}</button>
            </span>
            {newPw && pw && (
              <span className={`pwmeter s${strength.score}`} aria-live="polite">
                <i /><i /><i /><i /><em>{strength.text}</em>
              </span>
            )}
          </label>
        )}
        {mode === "signup" && (
          <label className="chk small agree">
            <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
            <span>I accept the <a href="/terms" target="_blank" rel="noopener">Terms</a> and <a href="/privacy" target="_blank" rel="noopener">Privacy policy</a>.</span>
          </label>
        )}

        {err && <div className="autherr" role="alert">{err}</div>}
        <button className="primary authgo" disabled={busy || (newPw && pw.length > 0 && pw.length < 10)}>
          {busy ? "Please wait…" : { signin: "Sign in", signup: "Create free account", code: "Confirm and sign in", forgot: "Send code", reset: "Save new password" }[mode]}
        </button>

        {(mode === "code" || mode === "reset") && (
          <p className="small muted center">
            Didn't get it? {wait > 0 ? `Send again in ${wait}s` : <button type="button" className="textbtn" onClick={resend} disabled={busy}>Send the code again</button>}
          </p>
        )}
        {mode !== "signin" && mode !== "signup" && (
          <p className="small center"><a href={withNext("#/signin")} onClick={() => { setMode("signin"); setNote(null); setErr(null); }}>Back to sign in</a></p>
        )}
        <p className="small muted center authsafe">We never ask for your exchange password, seed phrase or private keys.</p>
      </form>
    </AuthShell>
  );
}

/** Rough strength for the meter (the server has the final say: 10+ characters, not the email, not a common password). */
function passwordStrength(pw: string): { score: number; text: string } {
  if (pw.length < 10) return { score: 1, text: `${10 - pw.length} more character${pw.length === 9 ? "" : "s"} needed` };
  let kinds = 0;
  if (/[a-z]/.test(pw)) kinds++;
  if (/[A-Z]/.test(pw)) kinds++;
  if (/\d/.test(pw)) kinds++;
  if (/[^A-Za-z0-9]/.test(pw)) kinds++;
  const score = Math.min(4, 1 + (pw.length >= 14 ? 1 : 0) + (kinds >= 3 ? 1 : 0) + (kinds >= 4 || pw.length >= 18 ? 1 : 0));
  return { score, text: ["", "Weak", "Fair", "Good", "Strong"][score] };
}

/** The two-column frame: brand story with 3D candles on the left, the form on the right (stacked on phones). */
function AuthShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="authpage">
      <aside className="authbrand" aria-label="What you get with FlowRadar">
        <Candles3D mode="enter" label="3D candlesticks rising" />
        <h2 className="display">See where the money moves.</h2>
        <ul className="storyticks">
          <li>Whale trades and money flow on every coin, live</li>
          <li>Order book heatmaps and signals with their reasons</li>
          <li>Your plan on every phone and computer</li>
        </ul>
      </aside>
      <div className="authcard card">{children}</div>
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
  const acc = billing?.access;
  const plan = !acc || acc.tier === "free" ? "Free" : acc.tier === "trial" ? "Free trial" : acc.tier.charAt(0).toUpperCase() + acc.tier.slice(1);
  return (
    <AuthShell>
      <div className="authform">
        <h1>Your account</h1>
        <p className="muted">{billing?.user?.email}</p>
        <div className="mecard">
          <div><span className="muted small">Plan</span><b>{plan}</b></div>
          {acc && acc.exp > 0 && <div><span className="muted small">Until</span><b>{new Date(acc.exp * 1000).toLocaleDateString()}</b></div>}
          <a className="primary linkbtn" href="#/pricing">{acc && acc.tier !== "free" ? "Add days or upgrade" : "Upgrade to Lite or Pro"}</a>
        </div>
        <p className="small muted">Your plan follows you: sign in on any phone or computer to use it there.</p>
        <button type="button" onClick={async () => {
          try { await apiPost("/api/user/link", {}); setMsg("Any plan in this browser is now linked to your account."); } catch (e) { setMsg((e as Error).message); }
        }}>Link this browser's plan to my account</button>
        <form className="authsub" onSubmit={async (e) => {
          e.preventDefault();
          try { await apiPost("/api/user/password", { old: oldPw, new: newPw }); setMsg("Password changed. Other devices were signed out."); setOldPw(""); setNewPw(""); } catch (e2) { setMsg((e2 as Error).message); }
        }}>
          <h2>Change password</h2>
          <label className="field"><span>Current password</span><input type="password" autoComplete="current-password" value={oldPw} onChange={(e) => setOldPw(e.target.value)} /></label>
          <label className="field"><span>New password</span><input type="password" autoComplete="new-password" placeholder="At least 10 characters" value={newPw} onChange={(e) => setNewPw(e.target.value)} /></label>
          <button>Change password</button>
        </form>
        {msg && <p className="small" role="status">{msg}</p>}
        <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
          <button type="button" onClick={() => out(false)}>Sign out</button>
          <button type="button" className="ghost" onClick={() => out(true)}>Sign out on every device</button>
        </div>
        <DeleteAccount />
      </div>
    </AuthShell>
  );
}

/** Delete the account for good (Google Play asks for this inside the app). The password is asked again. */
function DeleteAccount() {
  const [open, setOpen] = useState(false);
  const [pw, setPw] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!open) {
    return <p className="small"><button type="button" className="ghost" onClick={() => setOpen(true)}>Delete my account</button></p>;
  }
  return (
    <form className="authsub" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true); setErr(null);
      try {
        await apiPost("/api/user/delete", { password: pw });
        setUserToken(""); // the plan key stays in this browser, so a paid plan keeps working here
        location.hash = "#/";
      } catch (e2) { setErr((e2 as Error).message); setBusy(false); }
    }}>
      <h2>Delete my account</h2>
      <p className="small muted">This deletes your account, your email address and every sign-in for good. It can't be undone. A plan you paid for stays in this browser; copy its license key first if you want to use it elsewhere.</p>
      <label className="field"><span>Your password</span><input type="password" autoComplete="current-password" required value={pw} onChange={(e) => setPw(e.target.value)} /></label>
      {err && <p className="small" role="alert">{err}</p>}
      <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
        <button className="danger" disabled={busy || !pw}>Delete for good</button>
        <button type="button" className="ghost" onClick={() => { setOpen(false); setPw(""); setErr(null); }}>Keep my account</button>
      </div>
    </form>
  );
}
