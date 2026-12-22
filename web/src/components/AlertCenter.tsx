import { useEffect, useRef, useState } from "react";
import { dismiss, testSound, updateSettings, useAlertSettings, useToasts } from "../alerts";
import { useAlertRules } from "../alertRules";
import { Icon } from "./Icon";

const TRADE_STEPS = [100_000, 250_000, 500_000, 1_000_000, 2_000_000, 5_000_000];
const ORDER_STEPS = [250_000, 500_000, 1_000_000, 2_000_000, 5_000_000, 10_000_000];
const label = (v: number) => (v >= 1e6 ? `$${v / 1e6}M` : `$${v / 1e3}K`);

/** Bell button in the top bar + settings panel. */
export function AlertBell() {
  const s = useAlertSettings();
  const rules = useAlertRules().rules.filter((r) => r.on).length;
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  // close on a click outside, the Esc key, or a page change
  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    const nav = () => setOpen(false);
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    window.addEventListener("hashchange", nav);
    return () => {
      document.removeEventListener("mousedown", down);
      document.removeEventListener("keydown", key);
      window.removeEventListener("hashchange", nav);
    };
  }, [open]);
  return (
    <div className="bellwrap" ref={box}>
      <button className={`bell ${s.enabled ? "on" : ""}`} onClick={() => setOpen(!open)} aria-label="Alert settings" aria-expanded={open}>
        <Icon name={s.enabled ? "bell" : "belloff"} size={15} /> <span className="small">Alerts</span>
      </button>
      {open && (
        <div className="bellpanel card">
          <div className="row between">
            <h3>Alerts</h3>
            <button className="small" onClick={() => setOpen(false)}>Close</button>
          </div>
          <a className="belllink" href="#/alerts">Your price, liquidation and order-flow alerts{rules ? ` (${rules} on)` : ""} →</a>
          <label className="chk"><input type="checkbox" checked={s.enabled} onChange={(e) => updateSettings({ enabled: e.target.checked })} /> Show alerts</label>
          <label className="chk"><input type="checkbox" checked={s.sound} onChange={(e) => updateSettings({ sound: e.target.checked })} /> Sound for market pop-ups (rising = buy, falling = sell)</label>
          <SoundSettings />
          <label className="chk"><input type="checkbox" checked={s.desktop} onChange={(e) => updateSettings({ desktop: e.target.checked })} /> Desktop notification when this tab is hidden</label>
          <div className="field">
            <span>Big market buy/sell (executed) of at least</span>
            <select aria-label="Smallest whale trade to alert" value={s.minTradeUsd} onChange={(e) => updateSettings({ minTradeUsd: Number(e.target.value) })}>
              {TRADE_STEPS.map((v) => <option key={v} value={v}>{label(v)}</option>)}
            </select>
          </div>
          <label className="chk"><input type="checkbox" checked={s.positions} onChange={(e) => updateSettings({ positions: e.target.checked })} /> Big traders going long / short, liquidations</label>
          <label className="chk"><input type="checkbox" checked={s.bigOrders} onChange={(e) => updateSettings({ bigOrders: e.target.checked })} /> Big limit orders: placed / filled / pulled</label>
          <div className="field">
            <span>Big order size at least</span>
            <select aria-label="Smallest big order to alert" value={s.minOrderUsd} onChange={(e) => updateSettings({ minOrderUsd: Number(e.target.value) })}>
              {ORDER_STEPS.map((v) => <option key={v} value={v}>{label(v)}</option>)}
            </select>
          </div>
          <label className="chk"><input type="checkbox" checked={s.walletMoves} onChange={(e) => updateSettings({ walletMoves: e.target.checked })} /> Whale wallet moves on the blockchains (BTC, ETH, USDT, USDC, XRP)</label>
          <label className="chk"><input type="checkbox" checked={s.traders} onChange={(e) => updateSettings({ traders: e.target.checked })} /> Moves of the top traders you follow (Hyperliquid)</label>
          <div className="field">
            <span>Wallet move size at least</span>
            <select aria-label="Smallest wallet move to alert" value={s.minMoveUsd} onChange={(e) => updateSettings({ minMoveUsd: Number(e.target.value) })}>
              {[1_000_000, 5_000_000, 10_000_000, 25_000_000, 50_000_000, 100_000_000].map((v) => <option key={v} value={v}>{label(v)}</option>)}
            </select>
          </div>
          <label className="chk"><input type="checkbox" checked={s.starredOnly} onChange={(e) => updateSettings({ starredOnly: e.target.checked })} /> Only my starred coins</label>
          <label className="chk"><input type="checkbox" checked={s.popularOnly} onChange={(e) => updateSettings({ popularOnly: e.target.checked })} /> Only popular coins (BTC, ETH, XRP, SOL, gold…)</label>
          <div className="field">
            <span>Only these coins (optional)</span>
            <input placeholder="e.g. BTC, XRP, XAU" value={s.watch} onChange={(e) => updateSettings({ watch: e.target.value })} />
          </div>
          <p className="muted small">Big orders only count after they stay in the book 10+ seconds, so quick fake orders don't trigger alerts.</p>
        </div>
      )}
    </div>
  );
}

/** Your own alerts ring, how loud, and a test: the same block under the bell and on the Alerts page. */
export function SoundSettings() {
  const s = useAlertSettings();
  return (
    <>
      <label className="chk"><input type="checkbox" checked={s.ruleSound} onChange={(e) => updateSettings({ ruleSound: e.target.checked })} /> Ring three times for your own alerts</label>
      <div className="row wrap" style={{ gap: 10 }}>
        <span className="seg small" role="group" aria-label="Sound volume">{(["soft", "loud", "max"] as const).map((v) => <button type="button" key={v} className={s.volume === v ? "on" : ""} aria-pressed={s.volume === v} onClick={() => updateSettings({ volume: v })}>{{ soft: "Soft", loud: "Loud", max: "Very loud" }[v]}</button>)}</span>
        <button type="button" className="small" onClick={testSound}>Test the sound</button>
      </div>
    </>
  );
}

/** Toast stack (bottom-right). */
export function Toasts() {
  const toasts = useToasts();
  return (
    <div className="toasts" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast toast-${t.kind} ${t.own ? "toast-own" : ""}`} role={t.own ? "alert" : undefined} onClick={() => { location.hash = t.href; dismiss(t.id); }}>
          <div className="toast-title">{t.title}</div>
          <div className="toast-body">{t.body}</div>
          <button className="toast-x" aria-label="Dismiss" onClick={(e) => { e.stopPropagation(); dismiss(t.id); }}>×</button>
        </div>
      ))}
    </div>
  );
}
