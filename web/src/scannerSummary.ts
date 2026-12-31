export function flowSummary(buy: number, sell: number) {
  const total = buy + sell;
  if (!(total > 0)) return "No trades in this window";
  const share = Math.round(100 * buy / total);
  const side = share === 50 ? "Balanced" : share > 50 ? "More buying" : "More selling";
  return `${side} · ${share}% buys / ${100 - share}% sells`;
}

export function snapshotAge(ts: number, now: number) {
  const seconds = Math.floor((now - ts) / 1000);
  if (!Number.isFinite(seconds) || ts <= 0 || seconds < -10) {
    return { warning: true, label: "Cannot verify snapshot time. Check your device clock." };
  }
  return {
    warning: seconds >= 15,
    label: seconds >= 15 ? `Stale snapshot · ${seconds}s old` : `Updated ${Math.max(0, seconds)}s ago`,
  };
}
