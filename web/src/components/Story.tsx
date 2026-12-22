import { useEffect, useRef, useState } from "react";
import { apiGet } from "../api";
import { usd, price } from "../format";
import { useLive } from "../store";
import Candles3D from "./Candles3D";
import CoinIcon from "./CoinIcon";

/** Home page story: what FlowRadar gives a trader, one chapter at a time. Every number shown is live from this server;
 * when there is nothing yet, the chapter says so instead of inventing a number. */
export default function Story() {
  return (
    <section className="story page" aria-labelledby="story-h">
      <header className="storyhead">
        <h2 id="story-h" className="display">Follow the money, <span className="dim">from the first whale to your phone.</span></h2>
        <p className="lede">Seven things FlowRadar does for you, live, every second.</p>
      </header>
      <Chapter n={1} title="Whales, the moment they hit" link={["#/whales", "Open the whale feed"]}
        text="One trade far bigger than normal for that coin shows up here as it prints, with side, size and price. Alerts can ping you.">
        <LiveWhales />
      </Chapter>
      <Chapter n={2} title="Where the money is flowing" link={["#/", "Open the scanner"]} flip
        text="Every coin's market buys and sells added up in dollars, over 1, 5, 15 and 60 minutes. The heaviest buying and selling rise to the top.">
        <LiveFlow />
      </Chapter>
      <Chapter n={3} title="Footprints of big money" link={["#/coin/spot/BTCUSDT", "Open the BTC heatmap"]}
        text="The order book heatmap shows where large orders wait, how long they stay, and whether they get filled or pulled when price arrives.">
        <Candles3D mode="scroll" label="3D candlesticks rising, an illustration of a market moving" />
      </Chapter>
      <Chapter n={4} title="Signals that show their homework" link={["#/signals", "See the signals and their record"]} flip
        text="Every signal ever shown is kept in a public record with its result after costs. When a test showed our setups lose after fees, we paused them instead of hiding it.">
        <LiveSignal />
      </Chapter>
      <Chapter n={5} title="Bots that prove themselves in public" link={["#/bot/arena", "Open the Bot Arena"]}
        text="Algo bots trade the live market with pretend money. Every result is shown after fees, losses included, and a bot is ranked only after 20 trades.">
        <ul className="storyticks">
          <li>Pretend money on the live market</li><li>Results after fees, every trade kept</li><li>Ranked only after 20 closed trades</li>
          <li>Copy one with your own demo bot</li>
        </ul>
      </Chapter>
      <Chapter n={6} title="Trade from one screen: Binance and MT5" link={["#/account", "Connect a demo account"]} flip
        text="Connect your Binance demo account, or your MT5 demo through the bridge on your PC, and act on what you see without switching apps.">
        <ul className="storyticks">
          <li>Your keys stay on the server, encrypted</li><li>Keys that can withdraw are refused</li>
          <li>Demo first; real money stays off unless the owner turns it on</li><li>Forex and gold from your MT5 broker</li>
        </ul>
      </Chapter>
      <Chapter n={7} title="All of it in your pocket" link={["#/app", "Get the Android app"]}
        text="The same live screens, alerts and signals on your phone. The website works on any phone too.">
        <div className="storyphone" aria-hidden="true"><div className="notch" /><Candles3D mode="enter" label="" /></div>
      </Chapter>
      <p className="small muted storynote">FlowRadar shows what traders did, not what the price will do. It is a data tool, not financial advice. Crypto trading is risky.</p>
    </section>
  );
}

function Chapter({ n, title, text, link, flip = false, children }: { n: number; title: string; text: string; link: [string, string]; flip?: boolean; children: React.ReactNode }) {
  return (
    <article className={`chapter ${flip ? "flip" : ""}`}>
      <div className="chaptertext">
        <span className="chapternum">{String(n).padStart(2, "0")}</span>
        <h3>{title}</h3>
        <p>{text}</p>
        <a className="linkbtn ghost small" href={link[0]}>{link[1]}</a>
      </div>
      <div className="chaptervis card">{children}</div>
    </article>
  );
}

function LiveWhales() {
  const whales = useLive((s) => s.whales);
  const list = whales.slice(0, 4);
  if (!list.length) return <p className="muted small storywait">Waiting for the next whale trade…</p>;
  return (
    <ul className="storyrows">
      {list.map((w) => (
        <li key={`${w.symbol}-${w.time}-${w.usd}`}>
          <span className="row" style={{ gap: 8 }}><CoinIcon base={w.symbol.replace(/USDT$/, "")} size={18} /><b>{w.symbol.replace(/USDT$/, "")}</b></span>
          <span className={w.side === "BUY" ? "up" : "down"}>{w.side === "BUY" ? "Market buy" : "Market sell"}</span>
          <b className={w.side === "BUY" ? "up" : "down"}>{usd(w.usd)}</b>
          <span className="muted">{price(w.price)}</span>
        </li>
      ))}
    </ul>
  );
}

function LiveFlow() {
  const sc = useLive((s) => s.scanner);
  const rows = [...(sc?.rows ?? [])].filter((r) => r.tf?.["5m"]).sort((a, b) => Math.abs(b.tf["5m"].d) - Math.abs(a.tf["5m"].d)).slice(0, 4);
  if (!rows.length) return <p className="muted small storywait">Adding up the last 5 minutes of trades…</p>;
  const max = Math.max(...rows.map((r) => Math.abs(r.tf["5m"].d)), 1);
  return (
    <ul className="storyrows flow">
      {rows.map((r) => {
        const d = r.tf["5m"].d;
        return (
          <li key={r.symbol}>
            <span className="row" style={{ gap: 8 }}><CoinIcon base={r.base} size={18} /><b>{r.base}</b></span>
            <span className="storybar"><i className={d >= 0 ? "buy" : "sell"} style={{ transform: `scaleX(${Math.abs(d) / max})` }} /></span>
            <b className={d >= 0 ? "up" : "down"}>{d >= 0 ? "+" : "−"}{usd(Math.abs(d))}</b>
          </li>
        );
      })}
      <li className="muted small">Net money in or out, last 5 minutes, live</li>
    </ul>
  );
}

interface Sig { symbol: string; side: string; setup: string; entry: number; sl: number; tp1: number; status: string; reasons: string[] }

function LiveSignal() {
  const box = useRef<HTMLDivElement>(null);
  const [sig, setSig] = useState<Sig | null | "none" | "paused">(null);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const io = new IntersectionObserver((es) => { // only asks the server when the chapter is on screen
      if (!es.some((e) => e.isIntersecting)) return;
      io.disconnect();
      apiGet<{ signals: Sig[]; paused?: boolean }>("/api/signals")
        .then((j) => setSig(j.paused ? "paused" : j.signals.find((s) => s.status === "Active") ?? j.signals[0] ?? "none"))
        .catch(() => setSig("none"));
    }, { rootMargin: "200px" });
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return (
    <div ref={box}>
      {sig === null && <p className="muted small storywait">Loading the latest signal…</p>}
      {sig === "none" && <p className="muted small storywait">No signal right now. Quiet markets have none, on purpose.</p>}
      {sig === "paused" && <p className="muted small storywait">Signals are paused: in an 18-month test, none of the setups made money after fees. Every past signal and its result stays in the public record.</p>}
      {sig && sig !== "none" && sig !== "paused" && (
        <div className="storysig">
          <div className="row" style={{ gap: 8 }}>
            <CoinIcon base={sig.symbol.replace(/USDT$/, "")} size={20} /><b>{sig.symbol.replace(/USDT$/, "")}</b>
            <span className={`badge ${sig.side === "LONG" ? "upbadge" : "downbadge"}`}>{sig.side === "LONG" ? "BUY" : "SELL"}</span>
            <span className="muted small">{sig.setup}, {sig.status.toLowerCase()}</span>
          </div>
          <dl className="siglv">
            <div><dt>Entry</dt><dd>{price(sig.entry)}</dd></div>
            <div><dt>Stop-loss</dt><dd className="down">{price(sig.sl)}</dd></div>
            <div><dt>Target 1</dt><dd className="up">{price(sig.tp1)}</dd></div>
          </dl>
          <p className="small muted">{sig.reasons[0]}</p>
        </div>
      )}
    </div>
  );
}
