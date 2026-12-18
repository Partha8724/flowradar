import { useState } from "react";
import { usd } from "../format";

const COST_EACH_SIDE = 0.0015; // 0.1% fee + 0.05% slippage, the same costs as the win rates

export interface Size { riskUsd: number; qty: number; value: number; leverage: number; lossAtStop: number; gainAtTp1: number }

/** How big a position is so that hitting the stop loses about riskPct of the account, fees and slippage included. */
export function positionSize(account: number, riskPct: number, entry: number, sl: number, tp1: number): Size | null {
  if (!(account > 0) || !(riskPct > 0) || !(entry > 0) || !(sl > 0) || entry === sl) return null;
  const riskUsd = (account * riskPct) / 100;
  const perUnit = Math.abs(entry - sl) + (entry + sl) * COST_EACH_SIDE;
  const qty = riskUsd / perUnit;
  const value = qty * entry;
  return {
    riskUsd, qty, value, leverage: value / account,
    lossAtStop: qty * perUnit,
    gainAtTp1: qty * (Math.abs(tp1 - entry) - (entry + tp1) * COST_EACH_SIDE),
  };
}

export default function SizeCalc({ entry, sl, tp1 }: { entry: number; sl: number; tp1: number }) {
  const saved = (() => { try { return JSON.parse(localStorage.getItem("fr-risk") || "{}"); } catch { return {}; } })();
  const [acct, setAcct] = useState<string>(saved.acct ?? "");
  const [risk, setRisk] = useState<string>(saved.risk ?? "1");
  const keep = (a: string, r: string) => { try { localStorage.setItem("fr-risk", JSON.stringify({ acct: a, risk: r })); } catch { /* private mode */ } };
  const z = positionSize(Number(acct), Number(risk), entry, sl, tp1);
  return (
    <details className="sigsize small">
      <summary>Position size for your account</summary>
      <div className="row" style={{ gap: 8, flexWrap: "wrap", margin: "6px 0" }}>
        <label>Account (USDT) <input inputMode="decimal" value={acct} placeholder="e.g. 1000" style={{ width: 90 }} onChange={(e) => { setAcct(e.target.value); keep(e.target.value, risk); }} /></label>
        <label>Risk per trade (%) <input inputMode="decimal" value={risk} style={{ width: 50 }} onChange={(e) => { setRisk(e.target.value); keep(acct, e.target.value); }} /></label>
      </div>
      {!z ? <div className="muted">Enter your account size to see how much to buy.</div> : (
        <div>
          Buy <b>{z.qty.toPrecision(4)}</b> coins, worth <b>{usd(z.value)}</b>. If the stop is hit you lose about <b className="down">{usd(z.lossAtStop)}</b>; at target 1 you make about <b className="up">{usd(z.gainAtTp1)}</b>, after 0.1% fee and 0.05% slippage each side.
          {z.leverage > 1 && <div className="warnline">That is {z.leverage.toFixed(1)}x your account: it needs futures leverage. On spot you can buy at most your account, which risks less than you chose.</div>}
        </div>
      )}
    </details>
  );
}
