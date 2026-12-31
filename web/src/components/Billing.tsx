import { useEffect, useRef, useState } from "react";
import { ApiError, apiGet, apiPost, getLicense, getToken, getUserToken, setLicense } from "../api";
import { apiUrl, useLive } from "../store";
import { Icon } from "./Icon";
import Login from "../pages/Login";
import TrustStrip from "./Trust";
import { tok } from "../theme";
import { SUPPORT_EMAIL } from "../contact";
import { UpiAdmin, UpiCheckout, type UpiInfo, UpiStatus, rupees } from "./Upi";

export interface Plan { key: string; name: string; price: number; days: number; features: string[]; about: string }
export interface Network { key: string; name: string; address: string; fee: string }
export interface Billing {
  enabled: boolean; trial_days: number; free_coins: string[]; plans: Plan[]; networks: Network[]; contact?: string; telegram?: string;
  features?: FeatureInfo[];
  /** the server's one answer to "can this visitor still start a free trial?" */
  trial_available?: boolean;
  accounts?: boolean; // email accounts switched on (ACCOUNTS_ENABLED + database)
  user?: { email: string; verified: boolean; trial_used: boolean } | null;
  access: { tier: string; features: string[]; exp: number; id: string };
  /** UPI with owner approval (India): the owner's UPI ID and the rupee prices */
  upi?: UpiInfo;
}

let cache: Billing | null = null;
const subs = new Set<(b: Billing) => void>();
export async function loadBilling(): Promise<Billing | null> {
  try {
    cache = await apiGet<Billing>("/api/billing");
    subs.forEach((f) => f(cache!));
    return cache;
  } catch {
    return null;
  }
}

export function useBilling(): Billing | null {
  const [b, setB] = useState<Billing | null>(cache);
  useEffect(() => {
    subs.add(setB);
    if (!cache) loadBilling();
    const on = () => loadBilling();
    window.addEventListener("fr-license", on);
    window.addEventListener("fr-user", on); // signed in or out: reload who is signed in
    return () => {
      subs.delete(setB);
      window.removeEventListener("fr-license", on);
      window.removeEventListener("fr-user", on);
    };
  }, []);
  return b;
}

/** The server's feature map (feature -> name, cheapest plan). Lock screens and Pricing read only this. */
export interface FeatureInfo { key: string; name: string; plan: string }

export function featureList(b: Billing | null): FeatureInfo[] {
  return b?.features ?? [];
}

export function featureName(b: Billing | null, key: string): string {
  return featureList(b).find((f) => f.key === key)?.name ?? "Paid feature";
}

/** The cheapest plan that unlocks a feature (same rule the server uses to check access). */
export function planFor(b: Billing | null, feature: string): Plan | undefined {
  const min = featureList(b).find((f) => f.key === feature)?.plan;
  return b?.plans.find((p) => p.key === min) ?? b?.plans.filter((p) => p.features.includes(feature)).sort((x, y) => x.price - y.price)[0];
}

/** What this visitor can use (everything when subscriptions are off). */
export function useCan(feature: string): boolean {
  const access = useAccess();
  if (!access) return true; // not known yet: the server still decides what is sent
  return access.tier === "owner" || access.features.includes(feature);
}

/** The visitor's plan: from the live connection when it has spoken, else from the billing check (works without live data). */
export function useAccess(): Billing["access"] | null {
  const b = useBilling();
  const live = useLive((s) => s.access);
  const known = useLive((s) => s.accessKnown);
  return known ? live : b?.access ?? null;
}

function left(ms: number): string {
  const d = ms - Date.now();
  if (d <= 0) return "ended";
  const days = Math.floor(d / 86_400_000), hours = Math.floor((d % 86_400_000) / 3_600_000);
  return days ? `${days}d ${hours}h left` : `${hours}h ${Math.floor((d % 3_600_000) / 60_000)}m left`;
}

/** Shared trial state for every button (top bar, lock screens, Pricing). */
export function useTrialAvailable(): boolean {
  const b = useBilling();
  return !!b?.trial_available;
}

/** How long the free trial is, in words: 30 days reads "1 month" (the pricing says "1 month free"). */
export function trialLength(days: number): string {
  return days === 30 ? "1 month" : `${days} day${days === 1 ? "" : "s"}`;
}

/** The same, before a noun: "1-month free trial", "3-day free trial". */
export function trialAdj(days: number): string {
  return days === 30 ? "1-month" : `${days}-day`;
}

/** Short label for trial buttons and the top-bar chip. */
export function trialShort(days: number): string {
  return `${trialLength(days)} free`;
}

/** The trial button, or "Get Pro" once the trial is used - the same everywhere. */
export function TrialOrPro({ small = false }: { small?: boolean }) {
  const b = useBilling();
  const can = useTrialAvailable();
  const [msg, setMsg] = useState<string | null>(null);
  const cls = `primary ${small ? "small" : ""}`;
  if (!b?.enabled) return null;
  return (
    <>
      {can
        ? <button className={cls} style={{ width: "auto" }} onClick={async () => setMsg(await startTrial())}>{small ? trialShort(b.trial_days) : `Start ${trialAdj(b.trial_days)} free trial`}</button>
        : <a className={`${cls} linkbtn`} href="#/pricing">Get Pro</a>}
      {msg && <span className="down small">{msg}</span>}
    </>
  );
}

/** With customer accounts on, buying or starting a trial needs a free account first: send the visitor to sign in,
 * then back to what they chose (see SignIn's "next"). Returns true when it redirected. */
export function needSignIn(b: Billing | null | undefined, next: string): boolean {
  if (!b?.accounts || getUserToken()) return false;
  location.hash = `#/signin?next=${encodeURIComponent(next)}`;
  return true;
}

export async function startTrial(): Promise<string | null> {
  try {
    const j = await apiPost<{ ok: boolean; license?: string; error?: string }>("/api/billing/trial", {});
    if (!j.ok || !j.license) return j.error ?? "Could not start the trial";
    window.dispatchEvent(new Event("fr-user")); // the account now shows its trial as used
    setLicense(j.license);
    return null;
  } catch (e) {
    if ((e as ApiError).status === 401) {
      location.hash = "#/signin?next=trial"; // accounts are on: a free account comes first (then back to the trial)
      return null;
    }
    return String((e as Error).message);
  }
}

/** Small plan chip in the top bar. */
export function PlanBadge() {
  const b = useBilling();
  const access = useAccess();
  if (!b?.enabled || !access || access.tier === "owner") return null;
  if (access.tier === "free") {
    if (getLicense()) return <a className="planbadge ended" href="#/pricing" title="Your plan has ended">Renew plan</a>;
    return b.trial_available
      ? <a className="planbadge free" href="#/pricing"><Icon name="spark" /> {trialShort(b.trial_days)}</a>
      : <a className="planbadge free" href="#/pricing">Get Pro</a>;
  }
  const label = access.tier === "trial" ? "Trial" : access.tier === "lite" ? "Lite" : "Pro";
  const ended = access.exp * 1000 <= Date.now();
  return <a className={`planbadge ${ended ? "ended" : access.tier}`} href="#/pricing" title="Your plan">{label}: {left(access.exp * 1000)}</a>;
}

/** Shown instead of a paid feature. */
export function Paywall({ feature, title, compact = false }: { feature: string; title?: string; compact?: boolean }) {
  const b = useBilling();
  const cheapest = planFor(b, feature);
  const canTrial = useTrialAvailable();
  return (
    <div className={`card paywall ${compact ? "compact" : ""}`}>
      <div className="lock"><Icon name="lock" size={22} /></div>
      <h3>{title ?? featureName(b, feature)}</h3>
      <p className="muted small">
        {cheapest ? `Included in ${cheapest.name} (${cheapest.price.toFixed(2)} USDT / ${cheapest.days} days)` : "Included in the paid plans"}
        {b && canTrial ? `, try everything free for ${trialLength(b.trial_days)}, no payment needed` : ""}
      </p>
      <div className="row" style={{ justifyContent: "center", gap: 10, flexWrap: "wrap" }}>
        {b?.accounts && !getUserToken()
          ? <a className="primary linkbtn" href={`#/signin?next=${encodeURIComponent(location.hash.replace(/^#\//, "") || "pricing")}`}>Sign in or create a free account</a>
          : <TrialOrPro />}
        {(canTrial || (b?.accounts && !getUserToken())) && <a className="primary linkbtn ghost" href="#/pricing">See plans</a>}
      </div>
    </div>
  );
}

function Copy({ text, label }: { text: string; label?: string }) {
  const [ok, setOk] = useState(false);
  return (
    <button className="small" onClick={() => { navigator.clipboard?.writeText(text); setOk(true); setTimeout(() => setOk(false), 1500); }}>
      {ok ? "Copied" : label ?? "Copy"}
    </button>
  );
}

interface Invoice { invoice: string; plan_name: string; network_name: string; address: string; amount: string; expires: number; days: number }

function Checkout({ plan, networks, onClose }: { plan: Plan; networks: Network[]; onClose: () => void }) {
  const contact = useBilling()?.contact || SUPPORT_EMAIL;
  const [net, setNet] = useState(networks[0]?.key ?? "");
  const [inv, setInv] = useState<Invoice | null>(null);
  const [qr, setQr] = useState("");
  const [status, setStatus] = useState<string>("");
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<{ license: string; until: number } | null>(null);
  const [, tick] = useState(0);
  const timer = useRef<number>();
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);

  const create = async () => {
    setErr(null);
    try {
      const j = await apiPost<Invoice & { ok: boolean; error?: string }>("/api/billing/invoice", { plan: plan.key, network: net });
      if (!j.ok) throw new Error(j.error);
      setInv(j);
      try { localStorage.setItem("fr.invoice", JSON.stringify(j)); } catch { /* ignore */ }
      const QRCode = (await import("qrcode")).default; // only downloaded when someone opens checkout
      setQr(await QRCode.toDataURL(j.address, { margin: 1, width: 220, color: { dark: tok("ink"), light: tok("paper") } }));
    } catch (e) {
      setErr(String((e as Error).message));
    }
  };

  useEffect(() => {
    if (!inv || done) return;
    const check = async () => {
      try {
        const j = await apiPost<{ ok: boolean; paid?: boolean; license?: string; until?: number; error?: string; retry?: boolean; saved_to_account?: boolean }>("/api/billing/check", { invoice: inv.invoice });
        if (j.paid && j.license) {
          setLicense(j.license);
          setDone({ license: j.license, until: j.until ?? 0 });
          try { localStorage.removeItem("fr.invoice"); } catch { /* ignore */ }
        } else setStatus(j.error ?? "Waiting for your payment on the blockchain…");
      } catch (e) {
        setStatus(String((e as Error).message));
      }
    };
    check();
    timer.current = window.setInterval(check, 15000);
    const t2 = window.setInterval(() => tick((x) => x + 1), 1000);
    return () => { window.clearInterval(timer.current); window.clearInterval(t2); };
  }, [inv, done]);

  return (
    <div className="modalwrap" onClick={onClose}>
      <div className="modal card" onClick={(e) => e.stopPropagation()}>
        <button className="toast-x" onClick={onClose}>×</button>
        {done ? (
          <div className="paidok">
            <div className="big up"><Icon name="checkcircle" size={44} /></div>
            <h2>Payment received - {plan.name} is active</h2>
            <p className="muted">Active until {new Date(done.until).toLocaleString()}. It's already unlocked in this browser.</p>
            <p className="small">Save your license key to use it on another phone or computer (Pricing → "I have a license key"):</p>
            <textarea readOnly className="lickey" value={done.license} />
            <Copy text={done.license} label="Copy license key" />
            <p className="small muted">Need a receipt? Email <a href={`mailto:${contact}?subject=${encodeURIComponent(`Receipt for FlowRadar ${plan.name}`)}`}>{contact}</a> with your transaction link.</p>
          </div>
        ) : !inv ? (
          <>
            <h2>Get {plan.name} for {plan.price.toFixed(2)} USDT</h2>
            <p className="muted small">{plan.days} days, pay with USDT straight to the owner's wallet. No card required.</p>
            <div className="tfield"><span>Pay with</span>
              <div className="seg full">
                {networks.map((n) => <button key={n.key} className={net === n.key ? "on" : ""} onClick={() => setNet(n.key)}>{n.name}</button>)}
              </div>
            </div>
            {err && <div className="down small">{err}</div>}
            <button className="primary" onClick={create} disabled={!net}>Continue</button>
          </>
        ) : (
          <>
            <h2>Send exactly {inv.amount} USDT</h2>
            <div className="realwarn" style={{ marginBottom: 10 }}>
              Network: <b>{inv.network_name}</b>. Send the <b>exact amount</b> (the last digits identify your payment) and only on this network.
              If you send from an exchange, make sure the amount that ARRIVES is exactly {inv.amount} (add the withdrawal fee on top).
            </div>
            <div className="paygrid">
              {qr && <img src={qr} alt="wallet address QR" width={180} height={180} className="qr" />}
              <div className="payinfo">
                <div className="tfield"><span>Amount (USDT)</span><div className="row"><code className="big">{inv.amount}</code><Copy text={inv.amount} /></div></div>
                <div className="tfield"><span>To address</span><div className="row"><code className="addr">{inv.address}</code><Copy text={inv.address} /></div></div>
                <div className="small muted">Pay within {Math.max(0, Math.floor((inv.expires - Date.now()) / 60000))} minutes. Keep this window open - it checks the blockchain every 15 seconds.</div>
              <div className="small muted">Paid but nothing happened? Email <a href={`mailto:${contact}`}>{contact}</a> with your transaction link, or see <a href="#/help">Help</a>. We answer 24/7.</div>
              </div>
            </div>
            <div className="paystatus"><span className="dotlive on" /> {status || "Waiting for your payment…"}</div>
          </>
        )}
      </div>
    </div>
  );
}

/** The plan's UPI price in rupees, 0 = no UPI for it. */
function upiPrice(b: Billing, plan: string): number {
  return b.upi?.enabled ? b.upi.prices?.[plan] ?? 0 : 0;
}

/** #/pricing */
export function PricingPage() {
  const b = useBilling();
  const acc = useAccess();
  const access = acc ?? { tier: "free", features: [], exp: 0, id: "" };
  const [buy, setBuy] = useState<Plan | null>(null);
  const [buyUpi, setBuyUpi] = useState<Plan | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [key, setKey] = useState("");
  // back from sign in (#/pricing?buy=pro or ?trial=1): carry on with what the visitor chose
  useEffect(() => {
    if (!b) return;
    const q = new URLSearchParams(location.hash.split("?")[1] ?? "");
    const want = q.get("buy"), trial = q.get("trial");
    if (!want && !trial) return;
    history.replaceState(null, "", "#/pricing");
    if (want?.startsWith("upi-")) { const p = b.plans.find((x) => `upi-${x.key}` === want); if (p && upiPrice(b, p.key)) setBuyUpi(p); }
    else if (want) { const p = b.plans.find((x) => x.key === want); if (p && b.networks.length) setBuy(p); }
    else if (trial && b.trial_available) startTrial().then(setMsg);
  }, [b]);
  if (!b) return <div className="page"><div className="skel" style={{ height: 300, borderRadius: 20 }} /></div>;
  if (!b.enabled) {
    return <div className="page"><div className="empty">Everything is free on this server - no plans needed.</div></div>;
  }
  return (
    <div className="page pricing">
      <div className="pagehead center">
        <div>
          <h1 className="display">Choose your plan.<span className="dim"> No automatic renewal.</span></h1>
          <p className="lede">{b.accounts
            ? `Pay internationally in USDT${b.upi?.enabled ? " or in India by UPI" : ""}. No card, nothing renews by itself. Your free account keeps your plan on every device.`
            : `Pay in USDT${b.upi?.enabled ? " or by UPI" : ""}. No card, no account, nothing renews by itself.`}</p>
          {b.trial_days > 0 && access.tier === "free" && b.trial_available && (
            <p className="trialhead"><Icon name="spark" /> <b>{`All Pro features free for ${trialLength(b.trial_days)}`}</b> · No payment required. Ends automatically.</p>
          )}
        </div>
      </div>
      {access.tier !== "free" && access.tier !== "owner" && (
        <div className="softbanner" style={{ margin: "0 auto 16px", maxWidth: 900 }}>
          Your plan: <b>{access.tier === "trial" ? "Free trial" : access.tier.charAt(0).toUpperCase() + access.tier.slice(1)}</b>, {left(access.exp * 1000)}. Buying now adds the days on top.
        </div>
      )}
      <UpiStatus />
      <div className="plans">
        <div className="card plan">
          <div className="pname">Free trial</div>
          <div className="pprice">Free<span> / {trialLength(b.trial_days)}</span></div>
          <div className="muted small">Everything in Pro. No payment, nothing to cancel.</div>
          <ul>{featureList(b).map((f) => <li key={f.key}><Icon name="check" size={14} /> {f.name}</li>)}</ul>
          {access.tier === "free" && b.trial_available
            ? <button className="primary" onClick={async () => setMsg(await startTrial())}>Start free trial</button>
            : <button disabled>{access.tier === "trial" ? "Trial active" : "Trial used"}</button>}
        </div>
        {b.plans.map((p) => (
          <div key={p.key} className={`card plan ${p.key === "pro" ? "featured" : ""}`}>
            {p.key === "pro" && <div className="ribbon">Most popular</div>}
            <div className="pname">{p.name}</div>
            <div className="pprice">{p.price.toFixed(2)}<span> USDT / {p.days} days</span></div>
            {upiPrice(b, p.key) > 0 && <div className="muted small">India · {rupees(upiPrice(b, p.key))} by UPI</div>}
            <ul>{featureList(b).map(({ key: k, name: f }) => <li key={k} className={p.features.includes(k) ? "" : "no"}>{p.features.includes(k) ? <Icon name="check" size={14} /> : <span aria-label="not included">—</span>} {f}</li>)}</ul>
            {(b.networks.length > 0 || !upiPrice(b, p.key)) && (
              <button className="primary" disabled={!b.networks.length} onClick={() => { if (!needSignIn(b, `buy-${p.key}`)) setBuy(p); }}>{b.networks.length ? (upiPrice(b, p.key) ? `Get ${p.name} with USDT` : `Get ${p.name}`) : "Payments not set up yet"}</button>
            )}
            {upiPrice(b, p.key) > 0 && (
              <button className={b.networks.length ? "" : "primary"} onClick={() => { if (!needSignIn(b, `buy-upi-${p.key}`)) setBuyUpi(p); }}>Pay {rupees(upiPrice(b, p.key))} by UPI</button>
            )}
          </div>
        ))}
      </div>
      {msg && <div className="down small" style={{ textAlign: "center", marginTop: 10 }}>{msg}</div>}
      <p className="planwords">
        <b>Without a plan:</b> live {b.free_coins.map((c) => c.replace(/USDT$/, "")).join(" and ") || "BTC and ETH"}, the Today page, the Bot Arena results and Chart school basics (candle patterns, support and resistance), free.{" "}
        <b>The {trialAdj(b.trial_days)} free trial</b> {b.accounts
          ? "needs no wallet and no payment: create a free account and start it with one tap, once per account."
          : "needs no wallet, no payment, no email and no account: one tap starts it, once per browser and network."}
      </p>
      <div className="faq planfaq">
        <details>
          <summary>What happens when the trial ends?</summary>
          <p>Nothing is charged and nothing renews: we never ask for a card. The page goes back to the free view (live {b.free_coins.map((c) => c.replace(/USDT$/, "")).join(" and ") || "BTC and ETH"}, Today and the Bot Arena). Choose Lite or Pro to restore the features included in that plan.</p>
        </details>
        <details>
          <summary>Are bot signals the same as the Signals page?</summary>
          <p>No. Pro includes live updates from paper-trading bots. The separate <a href="#/signals">Signals page</a> reports strategy results and shows when new signals are paused.</p>
        </details>
        <details>
          <summary>How do I get a refund?</summary>
          <p>Payments are generally not refundable because access starts straight away. We refund if you paid twice, paid more than the amount shown, or the service was down for most of your paid days. For duplicate payments or overpayments, email us within 7 days of payment. For downtime, email us within 7 days after your paid period ends. See <a href="#/refunds">Refunds</a>.</p>
        </details>
        <details>
          <summary>Can I use my key on my phone?</summary>
          <p>Yes. The key works on any phone or computer: open Pricing there, find "I have a license key" below and paste it.</p>
        </details>
      </div>
      <div style={{ maxWidth: 1100, margin: "26px auto 0" }}><TrustStrip /></div>
      <section className="card" style={{ maxWidth: 900, margin: "18px auto 0" }}>
        <h3>I have a license key</h3>
        <div className="row">
          <input className="grow" placeholder="FR-…" value={key} onChange={(e) => setKey(e.target.value.trim())} />
          <button onClick={async () => {
            setLicense(key);
            const nb = await loadBilling();
            setMsg(nb && nb.access.tier !== "free" ? null : "That key is not valid (or it has ended).");
            if (nb && nb.access.tier === "free") setLicense("");
          }} disabled={!key.startsWith("FR-")}>Use key</button>
        </div>
        <p className="muted small">The key was shown after your payment. It works on any phone or computer. Keep it private.</p>
      </section>
      <p className="muted small explain" style={{ textAlign: "center", margin: "16px auto" }}>
        Payments go directly to the owner's wallet on the blockchain{b.upi?.enabled ? " or the owner's UPI ID" : ""}. Questions, refunds or receipts: <a href={`mailto:${b.contact || SUPPORT_EMAIL}`}>{b.contact || SUPPORT_EMAIL}</a>.
        FlowRadar is a data and software tool, not financial advice -
        see the <a href="#/terms">Terms</a>. Trading is risky.
      </p>
      {buy && <Checkout plan={buy} networks={b.networks} onClose={() => setBuy(null)} />}
      {buyUpi && b.upi && <UpiCheckout plan={buyUpi} upi={b.upi} onClose={() => setBuyUpi(null)} />}
    </div>
  );
}

interface BizSettings {
  enabled: boolean; trc20: string; bep20: string; binance_key: string;
  binance_info: { read_only?: boolean; ip_restricted?: boolean; checked?: number };
  plans: Record<string, { price: number; days: number }>; trial_days: number; free_coins: string[]; ephemeral_disk: boolean; contact: string; telegram: string;
}

function PaymentSettings({ onSaved }: { onSaved: () => void }) {
  const [s, setS] = useState<BizSettings | null>(null);
  const [bk, setBk] = useState("");
  const [bs, setBs] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { apiGet<BizSettings>("/api/billing/settings").then(setS).catch(() => undefined); }, []);
  if (!s) return null;
  const save = async (extra: Record<string, unknown> = {}) => {
    setBusy(true);
    setMsg(null);
    try {
      const j = await apiPost<BizSettings & { ok: boolean; error?: string }>("/api/billing/settings", {
        enabled: s.enabled, trc20: s.trc20, bep20: s.bep20, plans: s.plans, trial_days: s.trial_days, free_coins: s.free_coins, contact: s.contact, telegram: s.telegram, ...extra,
      });
      if (!j.ok) throw new Error(j.error);
      setS(j);
      setBk("");
      setBs("");
      setMsg({ ok: true, text: "Saved. Customers see the new settings right away." });
      onSaved();
      loadBilling();
    } catch (e) {
      setMsg({ ok: false, text: String((e as Error).message) });
    } finally {
      setBusy(false);
    }
  };
  const plan = (k: string, f: "price" | "days", v: number) => setS({ ...s, plans: { ...s.plans, [k]: { ...s.plans[k], [f]: v } } });
  return (
    <section className="card trade bizsettings">
      <div className="row between wrap">
        <h3 style={{ margin: 0 }}>Payment settings</h3>
        <label className="chk"><input type="checkbox" checked={s.enabled} onChange={(e) => setS({ ...s, enabled: e.target.checked })} /> Subscriptions ON</label>
      </div>
      {s.ephemeral_disk && (
        <div className="softbanner" style={{ margin: 0 }}>
          This server is on Render's free plan: its disk is wiped on every restart, so settings saved here are lost then.
          Also put the wallet addresses in Render → your service → Environment (USDT_TRC20_ADDRESS, USDT_BEP20_ADDRESS).
        </div>
      )}
      <h4>1. Your wallet (where customers pay)</h4>
      <label className="tfield"><span>USDT TRC20 address (Tron) - starts with T</span>
        <input value={s.trc20} onChange={(e) => setS({ ...s, trc20: e.target.value.trim() })} placeholder="T…" spellCheck={false} />
      </label>
      <label className="tfield"><span>USDT BEP20 address (BNB Smart Chain) - starts with 0x (optional)</span>
        <input value={s.bep20} onChange={(e) => setS({ ...s, bep20: e.target.value.trim() })} placeholder="0x…" spellCheck={false} />
      </label>
      <div className="muted small">
        Binance: Wallet → Deposit → USDT → choose network TRX (Tron) or BSC → copy the address. Trust Wallet / TronLink addresses work too.
        Only paste the ADDRESS - never a seed phrase or private key.
      </div>
      <h4>2. Binance read-only key (recommended if the address is a Binance deposit address)</h4>
      <div className="muted small">
        When a customer pays from their own Binance account to your Binance address, Binance often moves it inside Binance with no
        blockchain transaction. With a read-only key FlowRadar also reads your Binance deposit history, so those payments unlock instantly too.
        Binance → API Management → Create API → tick ONLY "Enable Reading".
      </div>
      {s.binance_key ? (
        <div className="row between wrap small">
          <span className="up">Connected {s.binance_key}{s.binance_info.read_only ? ", read-only" : ", warning: it can also trade, a read-only key is safer"}{s.binance_info.ip_restricted ? ", IP-restricted" : ""}</span>
          <button className="small" disabled={busy} onClick={() => save({ binance_remove: true })}>Remove</button>
        </div>
      ) : (
        <div className="cards2" style={{ marginBottom: 0, gap: 10 }}>
          <label className="tfield"><span>API Key</span><input value={bk} onChange={(e) => setBk(e.target.value.trim())} autoComplete="off" spellCheck={false} /></label>
          <label className="tfield"><span>Secret Key</span><input type="password" value={bs} onChange={(e) => setBs(e.target.value.trim())} autoComplete="off" spellCheck={false} /></label>
        </div>
      )}
      <h4>3. Prices</h4>
      <div className="cards2" style={{ marginBottom: 0, gap: 10 }}>
        {Object.entries(s.plans).map(([k, p]) => (
          <div key={k} className="row" style={{ gap: 8 }}>
            <label className="tfield grow"><span>{k === "pro" ? "Pro" : "Lite"} price (USDT)</span><input type="number" step="0.01" value={p.price} onChange={(e) => plan(k, "price", Number(e.target.value))} /></label>
            <label className="tfield" style={{ width: 90 }}><span>Days</span><input type="number" value={p.days} onChange={(e) => plan(k, "days", Number(e.target.value))} /></label>
          </div>
        ))}
        <label className="tfield"><span>Free trial (0–7 days, 0 disables it)</span><input type="number" min="0" max="7" step="1" value={s.trial_days} onChange={(e) => setS({ ...s, trial_days: Number(e.target.value) })} /></label>
        <label className="tfield"><span>Free coins (comma separated)</span>
          <input value={s.free_coins.map((c) => c.replace(/USDT$/, "")).join(", ")} onChange={(e) => setS({ ...s, free_coins: e.target.value.split(",").map((x) => x.trim().toUpperCase()).filter(Boolean) })} />
        </label>
      </div>
      <h4>4. Customer support (email on Terms, Pricing, checkout and the footer; email and Telegram on the Help page)</h4>
      <label className="tfield"><span>Where customers can reach you about payments and refunds</span>
        <input type="email" value={s.contact ?? ""} onChange={(e) => setS({ ...s, contact: e.target.value.trim() })} placeholder={SUPPORT_EMAIL} />
      </label>
      <label className="tfield"><span>Support Telegram (shown on the Help page). Your username, like @flowradar_support</span>
        <input value={s.telegram ? `@${s.telegram.replace(/^@/, "")}` : ""} onChange={(e) => setS({ ...s, telegram: e.target.value.trim() })} placeholder="@yourname" />
      </label>
      {msg && <div className={`small ${msg.ok ? "up" : "down"}`}>{msg.text}</div>}
      <button className="primary" disabled={busy} onClick={() => save(bk && bs ? { binance_key: bk, binance_secret: bs } : {})}>
        {busy ? (bk ? "Checking the Binance key…" : "Saving…") : "Save settings"}
      </button>
    </section>
  );
}

/** Helps the owner turn on 2-step login: makes a key, shows it as a QR code for an authenticator app. */
function TwoStep() {
  const [on, setOn] = useState<boolean | null>(null);
  const [key, setKey] = useState("");
  const [qr, setQr] = useState("");
  useEffect(() => { fetch(apiUrl("/api/auth")).then((r) => r.json()).then((a) => setOn(!!a.code)).catch(() => undefined); }, []);
  const make = async () => {
    const A = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
    const b = crypto.getRandomValues(new Uint8Array(20));
    const k = Array.from(b, (x) => A[x % 32]).join("");
    setKey(k);
    const QRCode = (await import("qrcode")).default;
    setQr(await QRCode.toDataURL(`otpauth://totp/FlowRadar:owner?secret=${k}&issuer=FlowRadar`, { margin: 1, width: 180 }));
  };
  return (
    <section className="card trade" style={{ marginTop: 14 }}>
      <h3>2-step owner login {on ? <span className="pill up">ON</span> : <span className="pill">OFF</span>}</h3>
      <p className="muted small">
        {on
          ? "Owner login asks for your password AND a 6-digit code from your phone. Wrong tries lock the login for 15 minutes."
          : "Add a second lock: besides the password, owner login will ask for a 6-digit code from an app on your phone (Google Authenticator, Authy, Microsoft Authenticator)."}
      </p>
      {!on && !key && <button onClick={make}>Set up 2-step login</button>}
      {key && (
        <div className="twostep">
          {qr && <img src={qr} alt="QR code for your authenticator app" width={180} height={180} />}
          <ol className="small">
            <li>Open your authenticator app → Add → Scan QR code, and scan this. (Or type the key: <code>{key}</code>)</li>
            <li>Render → your environment group → add <code>OWNER_TOTP_SECRET</code> = <code>{key}</code> → Save, rebuild and deploy.</li>
            <li>From then on, owner login asks for the 6-digit code shown in the app.</li>
          </ol>
          <p className="muted small">Keep this key secret. Anyone with it and your password can log in as owner.</p>
        </div>
      )}
    </section>
  );
}

/** #/admin - owner only: payments, give licenses */
export function AdminPage() {
  const [d, setD] = useState<(Billing & { payments: PaidRow[]; payments_kept?: boolean; secret_set: boolean; online: number; online_paid: number; online_trial: number }) | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [plan, setPlan] = useState("pro");
  const [days, setDays] = useState(30);
  const [note, setNote] = useState("");
  const [made, setMade] = useState<string | null>(null);
  const load = () => {
    if (!getToken()) return setErr("login"); // not logged in: show the login form without asking the server
    apiGet<typeof d>("/api/billing/admin").then((j) => { setD(j); setErr(null); }).catch((e) => setErr(String(e.message)));
  };
  useEffect(() => { load(); const iv = window.setInterval(load, 15000); return () => window.clearInterval(iv); }, []);
  if (err) return <div className="page"><div className="loginwrap inline" style={{ minHeight: 0, paddingTop: 30 }}><Login compact onDone={load} /></div></div>;
  if (!d) return <div className="page"><div className="skel" style={{ height: 300, borderRadius: 20 }} /></div>;
  const income = d.payments.reduce((s, p) => s + Number(p.amount), 0);
  return (
    <div className="page">
      <div className="pagehead"><div><h1>Business</h1><p>Subscriptions, payments and licenses.</p></div></div>
      {!d.enabled && <div className="softbanner" style={{ margin: "0 0 14px" }}>Subscriptions are OFF - everyone sees everything. Turn them on in Payment settings below.</div>}
      {d.enabled && d.networks.length === 0 && <div className="softbanner" style={{ margin: "0 0 14px" }}>Add your wallet address below - until then customers can only start the free trial.</div>}
      <div className="stats">
        <div className="card stat"><div className="label">Online now</div><div className="value">{d.online}</div><div className="foot2">{d.online_paid} paid, {d.online_trial} on trial</div></div>
        <div className="card stat"><div className="label">Paid, all time</div><div className="value up">{income.toFixed(2)} USDT</div><div className="foot2">{d.payments.length} payments{d.payments_kept ? ", kept in your database" : ", since the last restart (add DATABASE_URL to keep them)"}</div></div>
        <div className="card stat"><div className="label">Wallets</div><div className="value" style={{ fontSize: 15 }}>{d.networks.map((n) => n.key.toUpperCase()).join(" + ") || "none"}</div><div className="foot2">{d.networks.map((n) => n.address.slice(0, 6) + "…" + n.address.slice(-4)).join(", ")}</div></div>
        <div className="card stat"><div className="label">Plans</div><div className="value" style={{ fontSize: 15 }}>{d.plans.map((p) => `${p.name} $${p.price}`).join(", ")}</div><div className="foot2">{d.trial_days}-day trial, free coins: {d.free_coins.join(", ")}</div></div>
      </div>
      <VisitsReport />
      <PaymentsReport rows={d.payments} />
      <UpiAdmin />
      <PaymentSettings onSaved={load} />
      <TwoStep />
      <div className="cards2" style={{ marginTop: 14 }}>
        <section className="card trade">
          <h3>Give a license</h3>
          <div className="muted small">For customers who paid by UPI / bank, gifts, or partners.</div>
          <label className="tfield"><span>Plan</span>
            <select aria-label="Plan" value={plan} onChange={(e) => setPlan(e.target.value)}>{d.plans.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}</select>
          </label>
          <label className="tfield"><span>Days</span><input type="number" value={days} onChange={(e) => setDays(Number(e.target.value))} /></label>
          <label className="tfield"><span>Note (who / how paid)</span><input value={note} onChange={(e) => setNote(e.target.value)} maxLength={60} /></label>
          <button className="primary" onClick={async () => {
            const j = await apiPost<{ license: string }>("/api/billing/issue", { plan, days, note });
            setMade(j.license);
          }}>Create license key</button>
          {made && <><textarea readOnly className="lickey" value={made} /><Copy text={made} label="Copy key" /><div className="muted small">Send this key to the customer: Pricing → "I have a license key".</div></>}
        </section>

      </div>
    </div>
  );
}


interface PaidRow {
  time: number; plan: string; amount: string; network: string; tx: string; license: string; until: number;
  from?: string; to?: string; wallet?: string; source?: string; user?: string; email?: string;
}

const short = (a: string) => (a.length > 14 ? `${a.slice(0, 6)}…${a.slice(-4)}` : a);
const addrUrl = (net: string, a: string) => (net === "trc20" ? `https://tronscan.org/#/address/${a}` : `https://bscscan.com/address/${a}`);
const txUrl = (net: string, tx: string) => (net === "trc20" ? `https://tronscan.org/#/transaction/${tx}` : `https://bscscan.com/tx/${tx}`);

interface VisitDay { day: string; visitors: number | null; signups: number; trials: number; payments: number }
/** Owner only: people, new accounts, trials and payments per day. */
function VisitsReport() {
  const [d, setD] = useState<{ days: VisitDay[]; telegram: number | null } | null>(null);
  useEffect(() => { apiGet<{ days: VisitDay[]; telegram: number | null }>("/api/visits").then(setD).catch(() => undefined); }, []);
  if (!d) return null;
  const week = d.days.slice(0, 7), sum = (k: "signups" | "trials" | "payments") => week.reduce((s, x) => s + x[k], 0);
  return (
    <section className="card payreport" style={{ margin: "14px 0" }}>
      <h3 style={{ margin: 0 }}>Visitors</h3>
      <div className="paysum">
        <div><span className="muted small">Today so far</span><b>{d.days[0].visitors ?? 0}</b><span className="muted small">people</span></div>
        <div><span className="muted small">New accounts</span><b>{sum("signups")}</b><span className="muted small">last 7 days</span></div>
        <div><span className="muted small">Trials started</span><b>{sum("trials")}</b><span className="muted small">last 7 days</span></div>
        <div><span className="muted small">Payments</span><b>{sum("payments")}</b><span className="muted small">last 7 days</span></div>
        {d.telegram !== null && <div><span className="muted small">On Telegram</span><b>{d.telegram}</b><span className="muted small">connected</span></div>}
      </div>
      <div className="tablewrap" style={{ maxHeight: 320, overflowY: "auto" }}>
        <table className="grid mini">
          <thead><tr><th className="left">Day (UTC)</th><th>Visitors</th><th>New accounts</th><th>Trials</th><th>Payments</th></tr></thead>
          <tbody>{d.days.map((x) => <tr key={x.day} style={{ cursor: "default" }}><td className="left">{x.day}</td><td>{x.visitors ?? "not counted"}</td><td>{x.signups}</td><td>{x.trials}</td><td>{x.payments}</td></tr>)}</tbody>
        </table>
      </div>
      <p className="muted small">Different people per day, about: two people on the same Wi-Fi with the same browser count as one. Robots and your own owner visits are left out.</p>
    </section>
  );
}

/** Owner only: every payment, who paid, from which wallet, into which of your wallets, with totals and a CSV. */
function PaymentsReport({ rows }: { rows: PaidRow[] }) {
  const [plan, setPlan] = useState("all");
  const [net, setNet] = useState("all");
  const [q, setQ] = useState("");
  const list = rows.filter((r) => (plan === "all" || r.plan === plan) && (net === "all" || r.network === net)
    && (!q || [r.email, r.from, r.tx, r.to].some((x) => (x ?? "").toLowerCase().includes(q.toLowerCase()))));
  const sum = (xs: PaidRow[]) => xs.reduce((s, r) => s + Number(r.amount), 0);
  const month = new Date(); month.setDate(1); month.setHours(0, 0, 0, 0);
  const groups = (key: (r: PaidRow) => string) => {
    const m = new Map<string, PaidRow[]>();
    rows.forEach((r) => m.set(key(r), [...(m.get(key(r)) ?? []), r]));
    return [...m.entries()].sort((a, b) => sum(b[1]) - sum(a[1]));
  };
  const csv = () => {
    const head = ["time_utc", "customer_email", "plan", "usdt", "network", "from_wallet", "to_wallet", "source", "tx", "license_until_utc"];
    const lines = list.map((r) => [new Date(r.time).toISOString(), r.email ?? "", r.plan, r.amount, r.network, r.from ?? "", r.to ?? r.wallet ?? "",
      r.source ?? "", r.tx, r.until ? new Date(r.until * 1000).toISOString() : ""].map((v) => `"${String(v).replace(/"/g, '""')}"`).join(","));
    const url = URL.createObjectURL(new Blob([[head.join(","), ...lines].join("\n")], { type: "text/csv" }));
    const a = document.createElement("a"); a.href = url; a.download = `flowradar-payments-${new Date().toISOString().slice(0, 10)}.csv`; a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <section className="card payreport" style={{ margin: "14px 0" }}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
        <h3 style={{ margin: 0 }}>Payments received</h3>
        <button onClick={csv} disabled={!list.length}>Download CSV</button>
      </div>
      <div className="paysum">
        <div><span className="muted small">This month</span><b className="up">{sum(rows.filter((r) => r.time >= month.getTime())).toFixed(2)} USDT</b></div>
        {groups((r) => r.plan).map(([k, xs]) => <div key={k}><span className="muted small">{k} plan</span><b>{sum(xs).toFixed(2)} USDT</b><span className="muted small">{xs.length} payment{xs.length === 1 ? "" : "s"}</span></div>)}
        {groups((r) => `${r.network}|${r.to || r.wallet || ""}`).map(([k, xs]) => {
          const [n, w] = k.split("|");
          return <div key={k}><span className="muted small">Into {n.toUpperCase()} {w ? short(w) : ""}</span><b>{sum(xs).toFixed(2)} USDT</b><span className="muted small">{xs.length} payment{xs.length === 1 ? "" : "s"}</span></div>;
        })}
      </div>
      <div className="row" style={{ gap: 8, flexWrap: "wrap", margin: "10px 0" }}>
        <select aria-label="Plan" value={plan} onChange={(e) => setPlan(e.target.value)}><option value="all">All plans</option>{[...new Set(rows.map((r) => r.plan))].map((p) => <option key={p}>{p}</option>)}</select>
        <select aria-label="Network" value={net} onChange={(e) => setNet(e.target.value)}><option value="all">All networks</option>{[...new Set(rows.map((r) => r.network))].map((n) => <option key={n} value={n}>{n.toUpperCase()}</option>)}</select>
        <input aria-label="Search" placeholder="Search email, wallet or tx" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {!rows.length ? <div className="muted small">No payments yet. Every payment also stays on the blockchain in your wallet.</div> : (
        <div className="tablewrap">
          <table className="grid mini">
            <thead><tr><th className="left">Time</th><th className="left">Customer</th><th>Plan</th><th>USDT</th><th>Network</th><th className="left">From wallet</th><th className="left">To your wallet</th><th className="left">Tx</th><th>Plan until</th></tr></thead>
            <tbody>{list.map((r) => (
              <tr key={r.tx} style={{ cursor: "default" }}>
                <td className="left">{new Date(r.time).toLocaleString()}</td>
                <td className="left">{r.email ?? <span className="muted">no account</span>}</td>
                <td>{r.plan}</td>
                <td className="up">{r.amount}</td>
                <td>{r.network.toUpperCase()}</td>
                <td className="left">{r.from ? <a href={addrUrl(r.network, r.from)} target="_blank" rel="noreferrer" title={r.from}>{short(r.from)}</a>
                  : <span className="muted">{r.source === "binance-internal" ? "Binance transfer" : r.source === "binance" ? "via Binance" : "not recorded"}</span>}</td>
                <td className="left">{(r.to || r.wallet) ? <a href={addrUrl(r.network, r.to || r.wallet || "")} target="_blank" rel="noreferrer" title={r.to || r.wallet}>{short(r.to || r.wallet || "")}</a> : "-"}</td>
                <td className="left">{r.source === "binance-internal" ? <span className="muted">{short(r.tx)}</span> : <a href={txUrl(r.network, r.tx)} target="_blank" rel="noreferrer">{short(r.tx)}</a>}</td>
                <td>{r.until ? new Date(r.until * 1000).toLocaleDateString() : "-"}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <div className="muted small" style={{ marginTop: 8 }}>Payments from before this update show only time, plan, amount and tx. Visible to you only.</div>
    </section>
  );
}
