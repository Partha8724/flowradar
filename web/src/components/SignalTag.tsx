import type { Signal } from "../types";

const LABEL: Record<Signal, string> = {
  HEAVY_BUY: "Heavy buying",
  BUYING: "Buying",
  NEUTRAL: "Neutral",
  SELLING: "Selling",
  HEAVY_SELL: "Heavy selling",
};

export default function SignalTag({ s }: { s: Signal }) {
  return <span className={`flowTag sig-${s}`}>{LABEL[s] ?? s}</span>;
}

export function DeltaBar({ buyPct }: { buyPct: number }) {
  return (
    <span className="dbar" title={`${buyPct.toFixed(1)}% aggressive buys`}>
      <span className="dbar-buy" style={{ width: `${buyPct}%` }} />
    </span>
  );
}
