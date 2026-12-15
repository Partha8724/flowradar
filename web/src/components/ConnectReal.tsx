import { useEffect, useState } from "react";
import { apiDelete, apiGet, apiPost, getAccount, setAccount } from "../api";
import { usd } from "../format";
import Login from "../pages/Login";
import { TERMS_VERSION, TermsText } from "../pages/Terms";
import { useAccount } from "./ConnectBinance";

interface TermsInfo { version: string; real_keys: "owner" | "all" | "off"; max_order_usd: number; max_orders_per_day: number; max_leverage: number; owner_logged_in: boolean }

/** Connect a REAL-money Binance key: terms, PIN, no-withdrawal check. */
export default function ConnectReal() {
  const [me] = useAccount("live");
  const [info, setInfo] = useState<TermsInfo | null>(null);
  const [key, setKey] = useState("");
  const [secret, setSecret] = useState("");
  const [label, setLabel] = useState("");
  const [pin, setPin] = useState("");
  const [pin2, setPin2] = useState("");
  const [agree, setAgree] = useState(false);
  const [risk, setRisk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const loadInfo = () => apiGet<TermsInfo>("/api/terms").then(setInfo).catch(() => undefined);
  useEffect(() => {
    loadInfo();
    window.addEventListener("fr-login", loadInfo);
    return () => window.removeEventListener("fr-login", loadInfo);
  }, []);

  if (!me || !info) return null;

  if (me.connected && me.account) {
    const i = me.account.info || {};
    return (
      <section className="card connect connected real">
        <div className="row between wrap">
          <div className="row">
            <span className="okdot red" />
            <div>
              <b>REAL Binance account connected</b>
              <div className="muted small">
                Key {me.account.key}{me.account.label ? ` · ${me.account.label}` : ""} · {i.spot ? "Spot" : ""}{i.spot && i.futures ? " + " : ""}{i.futures ? "Futures" : ""}
                {" · "}{i.ip_restricted ? "IP-restricted ✓" : "not IP-restricted"} · withdrawals off ✓
              </div>
            </div>
          </div>
          <button className="small" disabled={busy} onClick={async () => {
            if (!confirm("Disconnect your REAL Binance key? It is deleted from the server. Open orders and positions on Binance stay as they are.")) return;
            setBusy(true);
            try { await apiDelete("/api/accounts/me", getAccount("live")); } catch { /* ignore */ }
            setAccount("", "live");
            setBusy(false);
          }}>Disconnect</button>
        </div>
      </section>
    );
  }

  if (info.real_keys === "off") {
    return <section className="card connect"><b>Real-money trading is turned off on this server.</b></section>;
  }
  if (info.real_keys === "owner" && !info.owner_logged_in) {
    return (
      <section className="card connect">
        <h3>Real money: owner only</h3>
        <p className="muted small">On this server only the owner can connect a real-money key. Log in with the owner password first.</p>
        <div className="loginwrap inline" style={{ minHeight: 0 }}><Login compact /></div>
      </section>
    );
  }

  const pinOk = /^\d{6,12}$/.test(pin) && pin === pin2;
  const ready = key.trim().length >= 16 && secret.trim().length >= 16 && pinOk && agree && risk;
  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      const j = await apiPost<{ ok: boolean; token?: string; error?: string }>("/api/accounts", {
        kind: "live", api_key: key.trim(), api_secret: secret.trim(), label: label.trim(), pin,
        accept_terms: agree, terms_version: TERMS_VERSION,
      });
      if (!j.ok || !j.token) throw new Error(j.error || "Could not connect");
      setKey(""); setSecret(""); setPin(""); setPin2("");
      setAccount(j.token, "live");
    } catch (e) {
      setErr(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card connect real">
      <div className="realwarn">
        <b>REAL MONEY.</b> Orders placed here use the money in your real Binance account. You can lose it.
        Limits on this server: max {usd(info.max_order_usd)} per order, {info.max_orders_per_day} orders a day, leverage up to {info.max_leverage}×.
      </div>
      <h3>Connect your real Binance account</h3>
      <ol className="steps small">
        <li>On <a href="https://www.binance.com/en/my/settings/api-management" target="_blank" rel="noreferrer">binance.com → API Management</a>, create an API key (System generated).</li>
        <li>Edit restrictions: tick <b>Enable Reading</b> and <b>Enable Spot &amp; Margin Trading</b> and/or <b>Enable Futures</b>.</li>
        <li><b className="down">Do NOT tick Enable Withdrawals</b> - FlowRadar refuses keys that can withdraw.</li>
        <li>Recommended: <b>Restrict access to trusted IPs only</b> and add the public IP of the computer that runs FlowRadar.</li>
      </ol>
      <div className="trade">
        <label className="tfield"><span>API Key</span>
          <input value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" spellCheck={false} />
        </label>
        <label className="tfield"><span>Secret Key</span>
          <input type="password" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" spellCheck={false} />
        </label>
        <label className="tfield"><span>Name (optional)</span>
          <input value={label} onChange={(e) => setLabel(e.target.value)} maxLength={40} placeholder="e.g. My Binance" />
        </label>
        <div className="cards2" style={{ marginBottom: 0, gap: 10 }}>
          <label className="tfield"><span>Choose a PIN (6-12 digits)</span>
            <input type="password" inputMode="numeric" value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} autoComplete="new-password" />
          </label>
          <label className="tfield"><span>Repeat PIN</span>
            <input type="password" inputMode="numeric" value={pin2} onChange={(e) => setPin2(e.target.value.replace(/\D/g, ""))} autoComplete="new-password" />
          </label>
        </div>
        <div className="muted small">You type this PIN for every real order. 5 wrong PINs lock real trading for 15 minutes. It can't be recovered - if you forget it, disconnect and connect again.</div>
        <details className="termsbox">
          <summary>Read the Terms &amp; Conditions</summary>
          <TermsText />
        </details>
        <label className="chk small"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} /> I have read and accept the <a href="#/terms" target="_blank" rel="noreferrer">Terms &amp; Conditions</a> (version {TERMS_VERSION}).</label>
        <label className="chk small"><input type="checkbox" checked={risk} onChange={(e) => setRisk(e.target.checked)} /> I understand this is real money, I can lose it, and nothing here is financial advice.</label>
        {pin && pin2 && pin !== pin2 && <div className="down small">The two PINs are different.</div>}
        {err && <div className="down small">{err}</div>}
        <button className="primary sellbtn" disabled={busy || !ready} onClick={submit}>
          {busy ? "Checking the key with Binance…" : "Connect real account"}
        </button>
      </div>
    </section>
  );
}
