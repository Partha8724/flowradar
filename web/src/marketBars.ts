// Exchange and fallback feeds use Unix seconds. A duplicate is a revision.
export function cleanBars(raw: number[][]) {
  const byTime = new Map<number, number[]>();
  for (const row of raw) {
    if (!Array.isArray(row) || row.length < 6) continue;
    const [t,o,h,l,c,v,b] = row;
    if (![t,o,h,l,c,v].every(Number.isFinite) || !Number.isSafeInteger(t) ||
        t <= 0 || t > 100000000000 || l <= 0 || v < 0 ||
        h < Math.max(o,c) || l > Math.min(o,c)) continue;
    byTime.set(t,[t,o,h,l,c,v,Number.isFinite(b) && b >= 0 && b <= v ? b : -1]);
  }
  return [...byTime.values()].sort((a,b)=>a[0]-b[0]);
}

export const spacing: Record<string,number> = { "1m":60, "5m":300, "15m":900, "1h":3600, "4h":14400, "1d":86400 };
export function gaps(rows:number[][], step:number) {
  return rows.some((r,i)=>i>0 && r[0]-rows[i-1][0]!==step);
}
export function chartTime(t:number) {
  return new Date(t*1000).toISOString().slice(5,16).replace("T"," ")+" UTC";
}
