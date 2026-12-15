import { useEffect, useState } from "react";
import { apiDelete, apiGetAs, apiPost, getAccount, setAccount, type AccountKind } from "../api";

export interface Me {
  connected: boolean;
  allowed: boolean;
  account: { id: string; key: string; label: string; created: number; kind: AccountKind; info?: Record<string, boolean> } | null;
}

export function useAccount(kind: AccountKind = "demo"): [Me | null, () => void] {
  const [me, setMe] = useState<Me | null>(null);
  const load = () => {
    const tok = getAccount(kind);
    apiGetAs<Me>("/api/accounts/me", tok).then((j) => {
      if (!j.connected && tok) setAccount("", kind); // removed on the server -> forget it here too
      setMe(j);
    }).catch(() => setMe({ connected: false, allowed: false, account: null }));
  };
  useEffect(() => {
    load();
    window.addEventListener("fr-account", load);
    return () => window.removeEventListener("fr-account", load);
  }, []);
  return [me, load];
}

/** Connect a Binance DEMO API key straight from the website. */
export default function ConnectBinance({ compact = false }: { compact?: boolean }) {
  const [me] = useAccount();
  const [key, setKey] = useState("");
  const [secret, setSecret] = useState("");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState(!compact);

  if (!me) return null;
  if (me.connected && me.account) {
    return (
      <section className="card connect connected">
        <div className="row between wrap">
          <div className="row">
            <span className="okdot" />
            <div>
              <b>Binance demo connected</b>
              <div className="muted small">Key {me.account.key}{me.account.label ? ` · ${me.account.label}` : ""} · fake money only</div>
            </div>
          </div>
          <button className="small" disabled={busy} onClick={async () => {
            if (!confirm("Disconnect this key? Open bot trades will be closed and the key is deleted from the server.")) return;
            setBusy(true);
            try { await apiDelete("/api/accounts/me", getAccount("demo")); } catch { /* ignore */ }
            setAccount("", "demo");
            setBusy(false);
          }}>Disconnect</button>
        </div>
      </section>
    );
  }
  if (!me.allowed) return null;
  if (!open) {
    return (
      <section className="card connect">
        <div className="row between wrap">
          <div><b>Trade with your own Binance demo account</b><div className="muted small">Paste a demo API key - takes 1 minute, fake money.</div></div>
          <button className="primary" style={{ width: "auto" }} onClick={() => setOpen(true)}>Connect Binance</button>
        </div>
      </section>
    );
  }
  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      const j = await apiPost<{ ok: boolean; token?: string; error?: string }>("/api/accounts", { api_key: key.trim(), api_secret: secret.trim(), label: label.trim() });
      if (!j.ok || !j.token) throw new Error(j.error || "Could not connect");
      setKey("");
      setSecret("");
      setAccount(j.token, "demo");
    } catch (e) {
      setErr(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card connect">
      <h3>Connect your Binance demo account</h3>
      <ol className="steps small">
        <li>Open <a href="https://demo.binance.com" target="_blank" rel="noreferrer">demo.binance.com</a> and log in with your Binance account.</li>
        <li>Profile icon → <b>Demo Trading API</b> → <b>Create API</b>.</li>
        <li>Copy the <b>API Key</b> and <b>Secret Key</b> and paste them here.</li>
      </ol>
      <div className="trade">
        <label className="tfield"><span>API Key</span>
          <input value={key} onChange={(e) => setKey(e.target.value)} placeholder="64 letters and numbers" autoComplete="off" spellCheck={false} />
        </label>
        <label className="tfield"><span>Secret Key</span>
          <input type="password" value={secret} onChange={(e) => setSecret(e.target.value)} placeholder="shown once when you create the key" autoComplete="off" spellCheck={false} />
        </label>
        <label className="tfield"><span>Name (optional)</span>
          <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. Partha demo" maxLength={40} />
        </label>
        {err && <div className="down small">{err}</div>}
        <button className="primary" disabled={busy || key.trim().length < 16 || secret.trim().length < 16} onClick={submit}>
          {busy ? "Checking with Binance…" : "Connect"}
        </button>
        <div className="muted small">
          Only <b>demo</b> keys work here - real-money keys are refused. The key is checked with Binance, then stored encrypted on this
          server and linked to this browser only. Disconnect any time to delete it.
        </div>
      </div>
    </section>
  );
}
