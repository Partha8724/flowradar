import { useEffect, useState } from "react";
import { time } from "../format";
import { loadBigTraders, type BigTraderRow, type BigTradersView } from "../bigTraders";
import CoinIcon from "./CoinIcon";
import { Paywall, useAccess } from "./Billing";
import { LiveBadge } from "./MoneyFlow";

const LEAN: Record<BigTraderRow["lean"], { text: string; cls: string }> = {
  LONG: { text: "Mostly long", cls: "up" },
  SHORT: { text: "Mostly short", cls: "down" },
  EVEN: { text: "Split", cls: "muted" },
};

function pts(v: number | undefined): string {
  if (v === undefined) return "—";
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)} pts`;
}

function gapText(g: number | undefined): string {
  if (g === undefined) return "—";
  if (Math.abs(g) < 2) return "Same as the crowd";
  return g > 0 ? `${g.toFixed(1)} pts more long than the crowd` : `${Math.abs(g).toFixed(1)} pts more short than the crowd`;
}

/** 24 h: big traders' share long (solid) and the crowd's (dashed), 30-minute points. */
function Spark({ chart }: { chart: BigTraderRow["chart"] }) {
  if (chart.length < 2) return <span className="muted small">building…</span>;
  const W = 120, H = 34;
  const vals = chart.flatMap((p) => [p[1], p[2] ?? p[1]]);
  const lo = Math.min(...vals) - 1, hi = Math.max(...vals) + 1;
  const x = (i: number) => (i / (chart.length - 1)) * W;
  const y = (v: number) => H - ((v - lo) / (hi - lo)) * H;
  const line = (k: 1 | 2) => chart.map((p, i) => (p[k] === null ? null : `${x(i).toFixed(1)},${y(p[k] as number).toFixed(1)}`)).filter(Boolean).join(" ");
  const up = chart[chart.length - 1][1] >= chart[0][1];
  return (
    <svg className="btspark" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img"
      aria-label={`Big traders ${chart[0][1]}% to ${chart[chart.length - 1][1]}% long over 24 hours`}>
      {chart.some((p) => p[2] !== null) && <polyline points={line(2)} className="crowd" />}
      <polyline points={line(1)} className={up ? "top up" : "top down"} />
    </svg>
  );
}

export default function BigTradersBoard() {
  const access = useAccess();
  const [v, setV] = useState<BigTradersView | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loadedAt, setLoadedAt] = useState(0);
  const [, tick] = useState(0);
  const tier = access?.tier ?? "";
  const feats = access?.features.join(",") ?? "";

  useEffect(() => {
    let stop = false;
    const load = () => loadBigTraders()
      .then((d) => {
        if (stop) return;
        setV(d);
        setErr(null);
        setLoadedAt(Date.now());
      })
      .catch(() => !stop && setErr("Binance's futures data can't be reached from FlowRadar's server or from your browser right now. Nothing is shown rather than old or made-up numbers."));
    load();
    const iv = window.setInterval(load, 60_000); // Binance publishes a new point every 5 minutes
    const t = window.setInterval(() => tick((n) => n + 1), 15_000);
    return () => {
      stop = true;
      window.clearInterval(iv);
      window.clearInterval(t);
    };
  }, [tier, feats]);

  // Binance's newest point is at most ~10 minutes old when everything works
  const newest = v?.rows.length ? Math.max(...v.rows.map((r) => r.time)) : 0;
  const fresh = !!newest && Date.now() - newest < 15 * 60_000;
  const state = err && !v ? "offline" : !v ? "none" : fresh ? "live" : "stale";

  return (
    <section className="card bigboard" aria-label="Big traders on Binance futures">
      <div className="row between mfhead">
        <div>
          <h3>Big traders on Binance futures</h3>
          <p className="muted small">
            How the biggest accounts are positioned (Binance's top 20% by margin balance), next to all traders. Binance updates these numbers every 5 minutes.
          </p>
        </div>
        <LiveBadge state={state === "live" ? "live" : state} at={newest || loadedAt} />
      </div>
      {err && <div className="warnline small">{err}</div>}
      {!v && !err && <div className="muted small">Loading Binance's top-trader data…</div>}
      {v && !v.enabled && <div className="muted small">The big traders board is switched off on this server.</div>}
      {v && v.enabled && v.rows.length === 0 && !err && (
        <div className="muted small">{v.error ?? "Waiting for the first numbers from Binance (they arrive within a minute of the server starting)."}</div>
      )}
      {v && v.rows.length > 0 && (
        <div className="tablewrap">
          <table className="grid bttable">
            <thead>
              <tr>
                <th className="left">Coin</th>
                <th className="left">Big traders' positions</th>
                <th>1h change</th>
                <th>24h change</th>
                <th>Big accounts long</th>
                <th>All traders long</th>
                <th className="left">Big traders vs crowd</th>
                <th>Last 24h</th>
              </tr>
            </thead>
            <tbody>
              {v.rows.map((r) => (
                <tr key={r.symbol}>
                  <td className="left"><span className="coincell"><CoinIcon base={r.base} size={22} /><b>{r.base}</b></span></td>
                  <td className="left btpos">
                    <div className="row between small"><b className={LEAN[r.lean].cls}>{LEAN[r.lean].text}</b><span><b className="up">{r.top_pos_long.toFixed(1)}%</b> / <b className="down">{(100 - r.top_pos_long).toFixed(1)}%</b></span></div>
                    <div className="lsbar"><span style={{ width: `${r.top_pos_long}%` }} /></div>
                  </td>
                  <td className={`num ${(r.chg_1h ?? 0) > 0 ? "up" : (r.chg_1h ?? 0) < 0 ? "down" : ""}`}>{pts(r.chg_1h)}</td>
                  <td className={`num ${(r.chg_24h ?? 0) > 0 ? "up" : (r.chg_24h ?? 0) < 0 ? "down" : ""}`}>{pts(r.chg_24h)}</td>
                  <td className="num">{r.top_acc_long !== undefined ? `${r.top_acc_long.toFixed(1)}%` : "—"}</td>
                  <td className="num">{r.all_long !== undefined ? `${r.all_long.toFixed(1)}%` : "—"}</td>
                  <td className="left small">{gapText(r.gap)}</td>
                  <td><Spark chart={r.chart} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {v && v.rows.length > 0 && (
        <p className="small muted btfoot">
          {v.via === "browser" ? "Read by your browser straight from Binance" : "From Binance"}, newest point {time(newest)}.
          {" "}Positions = share of the big accounts' open positions that are long. Big accounts long = share of those accounts that are net long.
          {" "}Chart: big traders (solid) vs all traders (dashed). Market data, not advice.
        </p>
      )}
      {v && v.locked.length > 0 && <Paywall feature="positions" compact title={`Big traders on ${v.locked.join(", ")}`} />}
    </section>
  );
}
