import { useEffect, useState } from "react";
import { apiGet, apiPost, setLicense } from "../api";
import { tok } from "../theme";
import { Icon } from "./Icon";

/** UPI with owner approval: the buyer pays the owner's UPI ID, types the 12-digit UTR, the owner approves. */
export interface UpiInfo { enabled: boolean; upi_id?: string; name?: string; prices?: Record<string, number> }
export interface UpiPlan { key: string; name: string; days: number }

export interface UpiView {
  id: string; plan: string; plan_name: string; amount: number; status: "pending" | "approved" | "rejected";
  created: number; decided: number; reason: string; utr_end?: string; utr?: string; email?: string; until?: number;
  license?: string; claim?: string;
}

const CLAIMS = "fr.upi";

export function upiLink(upi: UpiInfo, amount: number, planName: string): string {
  const q = new URLSearchParams({ pa: upi.upi_id ?? "", pn: upi.name || "FlowRadar", am: amount.toFixed(2), cu: "INR", tn: `FlowRadar ${planName}` });
  return `upi://pay?${q.toString().replace(/\+/g, "%20")}`;
}

/** "4123 5678 9012" -> "412356789012"; "" when it is not 12 digits. */
export function cleanUtr(v: string): string {
  const s = v.replace(/[\s-]/g, "");
  return /^\d{12}$/.test(s) ? s : "";
}

export function rupees(n: number): string {
  return `₹${n.toLocaleString("en-IN")}`;
}

export function getClaims(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(CLAIMS) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string").slice(-5) : [];
  } catch {
    return [];
  }
}

function setClaims(c: string[]) {
  try {
    if (c.length) localStorage.setItem(CLAIMS, JSON.stringify(c.slice(-5)));
    else localStorage.removeItem(CLAIMS);
  } catch { /* ignore */ }
  window.dispatchEvent(new Event("fr-upi"));
}

const onPhone = () => /Android|iPhone|iPad/i.test(navigator.userAgent);

function CopyBtn({ text }: { text: string }) {
  const [ok, setOk] = useState(false);
  return <button className="small" onClick={() => { navigator.clipboard?.writeText(text); setOk(true); setTimeout(() => setOk(false), 1500); }}>{ok ? "Copied" : "Copy"}</button>;
}

/** The pay screen: UPI QR + UPI ID for the plan price, then the UTR form. */
export function UpiCheckout({ plan, upi, onClose }: { plan: UpiPlan; upi: UpiInfo; onClose: () => void }) {
  const amount = upi.prices?.[plan.key] ?? 0;
  const link = upiLink(upi, amount, plan.name);
  const [qr, setQr] = useState("");
  const [utr, setUtr] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<UpiView | null>(null);
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  useEffect(() => {
    let live = true;
    import("qrcode").then((m) => m.default.toDataURL(link, { margin: 1, width: 220, color: { dark: tok("ink"), light: tok("paper") } }))
      .then((u) => live && setQr(u)).catch(() => undefined);
    return () => { live = false; };
  }, [link]);

  const send = async () => {
    const u = cleanUtr(utr);
    if (!u) return setErr("The UTR is the 12-digit number on your UPI receipt (UPI Ref No / transaction ID).");
    setBusy(true);
    setErr(null);
    try {
      const j = await apiPost<UpiView & { ok: boolean; error?: string }>("/api/billing/upi/request", { plan: plan.key, utr: u });
      if (j.claim) setClaims([...getClaims(), j.claim]);
      setSent(j);
    } catch (e) {
      setErr(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modalwrap" onClick={onClose}>
      <div className="modal card" onClick={(e) => e.stopPropagation()}>
        <button className="toast-x" onClick={onClose}>×</button>
        {sent ? (
          <div className="paidok">
            <div className="big"><Icon name="send" size={44} /></div>
            <h2>Payment sent for checking</h2>
            <p className="muted">{sent.plan_name} for {rupees(sent.amount)}, UTR ending {sent.utr_end}. The owner checks it in the bank app and then unlocks your plan.</p>
            <p className="small muted">You can close this. The status shows on the Pricing page in this browser, and {plan.name} unlocks here by itself once it is approved.</p>
            <button className="primary" onClick={onClose}>OK</button>
          </div>
        ) : (
          <>
            <h2>Pay {rupees(amount)} by UPI for {plan.name}</h2>
            <p className="muted small">{plan.days} days. Pay with Google Pay, PhonePe, Paytm, BHIM or any UPI app. Nothing renews by itself.</p>
            <div className="paygrid">
              {qr && <img src={qr} alt="UPI QR code" width={180} height={180} className="qr" />}
              <div className="payinfo">
                <div className="tfield"><span>Amount</span><div className="row"><code className="big">{rupees(amount)}</code></div></div>
                <div className="tfield"><span>UPI ID</span><div className="row"><code className="addr">{upi.upi_id}</code><CopyBtn text={upi.upi_id ?? ""} /></div></div>
                {onPhone() && <button className="primary" onClick={() => { location.href = link; }}>Pay with a UPI app</button>}
              </div>
            </div>
            <div className="realwarn" style={{ marginTop: 12 }}>
              Pay exactly <b>{rupees(amount)}</b>. After paying, open the receipt in your UPI app and copy the <b>12-digit UTR</b> (UPI Ref No).
            </div>
            <label className="tfield"><span>UTR number</span>
              <input inputMode="numeric" autoComplete="off" placeholder="12 digits, like 412345678901" value={utr} maxLength={16}
                onChange={(e) => setUtr(e.target.value.replace(/[^\d\s-]/g, ""))} />
            </label>
            {err && <div className="down small">{err}</div>}
            <button className="primary" onClick={send} disabled={busy || !cleanUtr(utr)}>{busy ? "Sending…" : "I have paid, send the UTR"}</button>
            <p className="small muted">Never share your UPI PIN. FlowRadar only needs the UTR.</p>
          </>
        )}
      </div>
    </div>
  );
}

/** The buyer's UPI payments in this browser: waiting, approved (plan unlocks here) or rejected (with the reason). */
export function UpiStatus() {
  const [claims, setC] = useState<string[]>(getClaims());
  const [rows, setRows] = useState<Record<string, UpiView>>({});
  useEffect(() => {
    const on = () => setC(getClaims());
    window.addEventListener("fr-upi", on);
    return () => window.removeEventListener("fr-upi", on);
  }, []);
  useEffect(() => {
    if (!claims.length) return;
    let live = true;
    const check = async () => {
      const next: Record<string, UpiView> = {};
      for (const c of claims) {
        try {
          const j = await apiPost<UpiView>("/api/billing/upi/status", { claim: c });
          next[c] = j;
          if (j.status === "approved" && j.license) {
            const seen = `fr.upi.used.${j.id}`;
            if (!localStorage.getItem(seen)) { setLicense(j.license); localStorage.setItem(seen, "1"); }
          }
        } catch (e) {
          if ((e as { status?: number }).status === 404) setClaims(getClaims().filter((x) => x !== c)); // gone from the server
        }
      }
      if (live) setRows(next);
    };
    check();
    const iv = window.setInterval(check, 30000);
    return () => { live = false; window.clearInterval(iv); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [claims.join("|")]);
  const list = claims.map((c) => [c, rows[c]] as const).filter(([, r]) => r);
  if (!list.length) return null;
  return (
    <div className="upistatus">
      {list.map(([c, r]) => (
        <div key={c} className={`softbanner upi-${r.status}`} style={{ margin: "0 auto 10px", maxWidth: 900 }}>
          <b>UPI payment, {r.plan_name} {rupees(r.amount)}</b>, UTR ending {r.utr_end}:{" "}
          {r.status === "pending" && <>waiting for the owner to check it in the bank app. Your plan unlocks here by itself once it is approved.</>}
          {r.status === "approved" && <span className="up">approved. {r.plan_name} is active{r.until ? ` until ${new Date(r.until).toLocaleDateString()}` : ""}.</span>}
          {r.status === "rejected" && <span className="down">not approved: {r.reason}</span>}
          {r.status !== "pending" && <button className="toast-x" aria-label="Hide" onClick={() => setClaims(getClaims().filter((x) => x !== c))}>×</button>}
          {r.status === "approved" && r.license && (
            <details className="small"><summary>License key for your other devices</summary><textarea readOnly className="lickey" value={r.license} /><CopyBtn text={r.license} /></details>
          )}
        </div>
      ))}
    </div>
  );
}

interface UpiSettings { upi_id: string; name: string; prices: Record<string, number>; enabled: boolean; payments_on: boolean; kept: boolean }

/** Owner page: UPI settings and the payments waiting to be checked. */
export function UpiAdmin() {
  const [d, setD] = useState<{ settings: UpiSettings; requests: UpiView[] } | null>(null);
  const [s, setS] = useState<UpiSettings | null>(null);
  const [show, setShow] = useState<"pending" | "all">("pending");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [reason, setReason] = useState<Record<string, string>>({});
  const load = () => apiGet<{ settings: UpiSettings; requests: UpiView[] }>("/api/billing/upi/admin")
    .then((j) => { setD(j); setS((cur) => cur ?? j.settings); }).catch(() => undefined);
  useEffect(() => { load(); const iv = window.setInterval(load, 20000); return () => window.clearInterval(iv); }, []);
  if (!d || !s) return null;
  const act = async (body: Record<string, unknown>, ok: string) => {
    try {
      const j = await apiPost<{ settings: UpiSettings; requests: UpiView[] }>("/api/billing/upi/admin", body);
      setD(j);
      if (body.action === "settings") setS(j.settings);
      setMsg({ ok: true, text: ok });
    } catch (e) {
      setMsg({ ok: false, text: String((e as Error).message) });
    }
  };
  const pending = d.requests.filter((r) => r.status === "pending");
  const rows = show === "pending" ? pending : d.requests;
  return (
    <section className="card upiadmin" style={{ marginTop: 14 }}>
      <h3>UPI payments {d.settings.enabled ? <span className="pill up">ON</span> : <span className="pill">OFF</span>} {pending.length > 0 && <span className="pill livepill">{pending.length} to check</span>}</h3>
      <div className="muted small">Buyers pay your UPI ID and send the 12-digit UTR. Find the payment in your bank app by UTR and amount, then press Approve. Reject shows your reason to the buyer.</div>
      {!d.settings.payments_on && <div className="softbanner" style={{ margin: "10px 0" }}>Subscriptions are OFF, so UPI is hidden. Turn them on in Payment settings.</div>}
      {!d.settings.kept && <div className="softbanner" style={{ margin: "10px 0" }}>No database: UPI payments are lost on restart. Add DATABASE_URL.</div>}
      <div className="seg" style={{ margin: "10px 0" }}>
        <button className={show === "pending" ? "on" : ""} onClick={() => setShow("pending")}>To check ({pending.length})</button>
        <button className={show === "all" ? "on" : ""} onClick={() => setShow("all")}>All</button>
      </div>
      {rows.length === 0 ? <div className="muted small">{show === "pending" ? "Nothing to check." : "No UPI payments yet."}</div> : (
        <div className="tablewrap">
          <table className="grid mini">
            <thead><tr><th className="left">Sent</th><th className="left">UTR</th><th>Amount</th><th className="left">Plan</th><th className="left">Account</th><th className="left">Status</th><th /></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="left">{new Date(r.created).toLocaleString()}</td>
                  <td className="left"><code>{r.utr}</code></td>
                  <td className="num">{rupees(r.amount)}</td>
                  <td className="left">{r.plan_name}</td>
                  <td className="left">{r.email || <span className="muted">not signed in</span>}</td>
                  <td className="left">{r.status === "approved" ? <span className="up">Approved{r.until ? `, until ${new Date(r.until).toLocaleDateString()}` : ""}</span>
                    : r.status === "rejected" ? <span className="down" title={r.reason}>Rejected</span> : "Waiting"}</td>
                  <td className="left">
                    {r.status === "pending" && (
                      <div className="row">
                        <button className="primary small" onClick={() => act({ action: "approve", id: r.id }, `Approved: ${r.plan_name} unlocked for UTR ${r.utr}.`)}>Approve</button>
                        <input className="small" placeholder="Reason (optional)" value={reason[r.id] ?? ""} maxLength={160} onChange={(e) => setReason({ ...reason, [r.id]: e.target.value })} />
                        <button className="small" onClick={() => act({ action: "reject", id: r.id, reason: reason[r.id] ?? "" }, `Rejected UTR ${r.utr}.`)}>Reject</button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h4 style={{ marginTop: 16 }}>UPI settings</h4>
      <div className="cards2" style={{ marginBottom: 0, gap: 10 }}>
        <label className="tfield grow"><span>Your UPI ID</span><input placeholder="yourname@okhdfcbank" value={s.upi_id} onChange={(e) => setS({ ...s, upi_id: e.target.value.trim() })} /></label>
        <label className="tfield grow"><span>Name shown in the UPI app</span><input placeholder="FlowRadar" value={s.name} maxLength={50} onChange={(e) => setS({ ...s, name: e.target.value })} /></label>
      </div>
      <div className="cards2" style={{ marginBottom: 0, gap: 10 }}>
        {(["lite", "pro"] as const).map((k) => (
          <label key={k} className="tfield grow"><span>{k === "pro" ? "Pro" : "Lite"} price (₹, whole rupees)</span>
            <input type="number" step="1" min={1} value={s.prices[k] ?? 0} onChange={(e) => setS({ ...s, prices: { ...s.prices, [k]: Number(e.target.value) } })} />
          </label>
        ))}
      </div>
      <button className="primary" onClick={() => act({ action: "settings", upi_id: s.upi_id, name: s.name, prices: s.prices }, "UPI settings saved.")}>Save UPI settings</button>
      <div className="muted small">Only your UPI ID is shown to buyers. Never type a bank account number or UPI PIN here.</div>
      {msg && <div className={`small ${msg.ok ? "up" : "down"}`}>{msg.text}</div>}
    </section>
  );
}
