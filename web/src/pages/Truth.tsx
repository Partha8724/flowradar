import { useEffect, useRef, useState } from "react";
import { ApiError, apiPost } from "../api";
import { Paywall } from "../components/Billing";
import { price, usd } from "../format";
import { tok } from "../theme";

export interface Tip { symbol: string | null; side: "long" | "short" | null; entry: number | null; targets: number[]; stop: number | null; leverage: number | null; hype: boolean }
type Tone = "down" | "warn" | "plain";
interface Luck { win: number | null; moments: number; neither: number; avg: number | null; need: number; coin: number; from: number; to: number; tf: string; similar: { win: number; moments: number; above: boolean } | null }
interface Past { result: "never" | "open" | "target" | "stop" | "liquidated"; hit?: number; time?: number; filled?: number; move?: number; last: number; tf: string }
export interface Result { tip: Tip; guessed: boolean; price: number; tp: number; sl: number; luck: Luck; leverage: { price: number; away: number; before_stop: boolean } | null; past: Past | null;
  whales: { buy: number; sell: number; trades: number; minutes: number } | null; headline: { tone: Tone; text: string }; missing: string[]; left: number | null }
interface Fields { symbol: string; side: "" | "long" | "short"; entry: string; targets: string; stop: string; leverage: string }

const EXAMPLE = "BTC buy 95,000\nTarget 96,500\nStop 88,000\nLeverage 20x";
const EMPTY: Fields = { symbol: "", side: "", entry: "", targets: "", stop: "", leverage: "" };
const LINK = "https://flowradar.dpdns.org/#/truth";
const p0 = (x: number | null) => (x === null ? "?" : `${Math.round(x * 100)}%`);
const p1 = (x: number) => `${(Math.abs(x) * 100).toFixed(Math.abs(x) < 0.1 ? 2 : 1)}%`;
const base = (s: string | null) => (s ?? "").replace(/USDT$/, "");
const show = (n: number | null) => (n === null ? "" : String(+n.toPrecision(10)));
const toFields = (t: Tip): Fields => ({ symbol: base(t.symbol), side: t.side ?? "", entry: show(t.entry), targets: t.targets.map(show).join(" / "), stop: show(t.stop), leverage: show(t.leverage) });
export const splitTargets = (s: string) => s.split(/[/;\s]+|,(?!\d{3}(?:\D|$))/).map((x) => x.trim()).filter(Boolean);
const mins = (n: number) => (n === 1 ? "minute" : n >= 60 ? "hour" : `${n} minutes`);
const when = (ms: number) => new Date(ms).toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

/** What really happened to an old tip. */
export function pastText(r: Result): { tone: "up" | "down" | "warn"; title: string; text: string } {
  const p = r.past!, m = p1(p.move ?? 0), at = p.time ? ` on ${when(p.time)}` : "";
  switch (p.result) {
    case "never": return { tone: "warn", title: "It never started", text: `The price never came back to the entry of ${price(r.tip.entry ?? 0)}. The price now is ${price(p.last)}.` };
    case "target": return { tone: "up", title: "It reached its target", text: `Target ${p.hit! > 1 ? `${p.hit} of ${r.tip.targets.length}` : "1"} was reached before the stop${at}. Target 1 was a ${m} move, before fees and leverage.` };
    case "stop": return { tone: "down", title: "It lost", text: `The stop-loss was hit first${at}: a ${m} move against the trade, before fees and leverage.` };
    case "liquidated": return { tone: "down", title: "The exchange would have closed it", text: `With ${r.tip.leverage}x, all the money in the trade was gone${at}, before the target or the stop.` };
    default: return { tone: "warn", title: "It is still open", text: `Neither the target nor the stop was reached yet. It is ${(p.move ?? 0) >= 0 ? "up" : "down"} ${m}.` };
  }
}

/** The meaning of the luck score in one honest sentence. */
export function luckText(l: Luck): string {
  if (l.win === null) return "In the past the price reached neither the target nor the stop in time, so there is no score.";
  if (l.win >= l.need) return `To make money after fees, a trade like this must win at least ${p0(l.need)}. Lately even random trades did, because the coin was moving that way. That can change any day.`;
  return `To make money after fees, a trade like this must win at least ${p0(l.need)}. Random trades did not reach that, so whoever wrote this tip needs real skill.`;
}

/** #/truth: paste a trading tip, see what its numbers really mean. */
export default function Truth() {
  const [text, setText] = useState("");
  const [f, setF] = useState<Fields | null>(null);
  const [hype, setHype] = useState(false);
  const [need, setNeed] = useState<string[]>([]);
  const [old, setOld] = useState(false);
  const [posted, setPosted] = useState("");
  const [r, setR] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [locked, setLocked] = useState("");
  const [left, setLeft] = useState<number | null>(null);
  const [msg, setMsg] = useState("");
  const out = useRef<HTMLDivElement>(null), alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => { if (r) out.current?.scrollIntoView?.({ behavior: "smooth", block: "start" }); }, [r]);

  const check = async (x: Fields, h: boolean) => {
    const at = old ? new Date(posted).getTime() : 0;
    if (old && !at) { setErr("Choose when the tip was posted, or pick \"New tip\"."); return; }
    const a = await apiPost<Result>("/api/truth", { tip: { ...x, targets: splitTargets(x.targets), hype: h }, posted: at || undefined });
    if (!alive.current) return;
    setNeed(a.missing); setLeft(a.left);
    if (!a.missing.length) setR(a);
  };
  const go = async (read: boolean) => {
    if (busy) return;
    setBusy(true); setErr(""); setLocked(""); setR(null); setMsg("");
    try {
      if (read || !f) {
        const a = await apiPost<{ tip: Tip; missing: string[]; left: number | null }>("/api/truth", { text });
        if (!alive.current) return;
        const x = toFields(a.tip);
        setF(x); setHype(a.tip.hype); setNeed(a.missing); setLeft(a.left);
        if (!a.missing.length) await check(x, a.tip.hype);
      } else await check(f, hype);
    } catch (e) {
      if (!alive.current) return;
      if (e instanceof ApiError && e.status === 402) setLocked(e.message);
      else setErr(e instanceof ApiError ? e.message : "Can't reach the server. Try again in a minute.");
    } finally { if (alive.current) setBusy(false); }
  };
  const put = (k: keyof Fields, v: string) => { setF((x) => ({ ...(x ?? EMPTY), [k]: v })); setNeed((n) => n.filter((i) => i !== k)); };
  const field = (k: "symbol" | "entry" | "targets" | "stop" | "leverage", label: string, hint: string) => (
    <label className={`field ${need.includes(k) ? "tcneed" : ""}`}><span>{label}</span>
      <input value={f?.[k] ?? ""} aria-label={label} placeholder={hint} inputMode={k === "symbol" ? "text" : "decimal"} onChange={(e) => put(k, k === "symbol" ? e.target.value.toUpperCase() : e.target.value)} />
    </label>
  );
  const share = async () => {
    if (!r) return;
    try {
      const blob = await card(r), file = new File([blob], "flowradar-truth-check.png", { type: "image/png" });
      if (navigator.canShare?.({ files: [file] })) await navigator.share({ files: [file], text: `${r.headline.text} ${LINK}` });
      else {
        const url = URL.createObjectURL(blob), a = document.createElement("a");
        a.href = url; a.download = file.name; a.click(); window.setTimeout(() => URL.revokeObjectURL(url), 5000);
        setMsg("Picture saved. You can post it anywhere.");
      }
    } catch (e) { if ((e as Error).name !== "AbortError") setMsg("The picture could not be made on this device."); }
  };
  const pt = r?.past ? pastText(r) : null, w = r?.whales;

  return (
    <div className="page truth">
      <div className="pagehead"><div>
        <h1>Truth Check</h1>
        <p>Got a trading tip on Telegram, WhatsApp or YouTube? Paste it here before you risk any money.</p>
      </div></div>

      <section className="card tcform">
        <textarea value={text} rows={5} maxLength={2000} aria-label="Paste the tip" placeholder={EXAMPLE} onChange={(e) => setText(e.target.value)} />
        <div className="row wrap" style={{ gap: 12 }}>
          <div className="seg" role="group" aria-label="Is the tip new or old?">
            <button type="button" className={old ? "" : "on"} aria-pressed={!old} onClick={() => setOld(false)}>New tip</button>
            <button type="button" className={old ? "on" : ""} aria-pressed={old} onClick={() => setOld(true)}>Old tip: did it win?</button>
          </div>
          {old && <label className="tcwhen"><span className="small muted">Posted on</span><input type="datetime-local" value={posted} aria-label="When the tip was posted" onChange={(e) => setPosted(e.target.value)} /></label>}
        </div>
        <div className="row wrap" style={{ gap: 12 }}>
          <button className="primary tcgo" disabled={busy || !text.trim()} onClick={() => void go(true)}>{busy ? "Checking…" : "Check this tip"}</button>
          {!text && <button type="button" onClick={() => setText(EXAMPLE)}>Try an example</button>}
          {left !== null && <span className="small muted">{left} free check{left === 1 ? "" : "s"} left today</span>}
        </div>
      </section>

      {f && (
        <section className="card tcform">
          <div><h3 style={{ margin: 0 }}>{need.length ? "Some parts are missing" : "What we read"}</h3>
            <p className="small muted" style={{ margin: "4px 0 0" }}>{need.includes("stop") ? "This tip has no stop-loss. That is a warning sign: nobody said when to get out. Add one to see the numbers." : need.length ? "Fill in the marked boxes from the tip." : "If something is wrong, change it and check again."}</p></div>
          <div className="stgrid">
            {field("symbol", "Coin", "BTC")}
            <div className={`field ${need.includes("side") ? "tcneed" : ""}`}><span>Direction</span><span className="seg">
              {([["long", "Buy"], ["short", "Sell"]] as ["long" | "short", string][]).map(([k, l]) => <button type="button" key={k} className={f.side === k ? "on" : ""} aria-pressed={f.side === k} onClick={() => put("side", k)}>{l}</button>)}</span></div>
            {field("entry", "Entry price", "price now")}
            {field("targets", "Targets", "96500 / 98000")}
            {field("stop", "Stop-loss", "none given")}
            {field("leverage", "Leverage", "none")}
          </div>
          <div><button disabled={busy} onClick={() => void go(false)}>{busy ? "Checking…" : "Check again"}</button></div>
        </section>
      )}
      {err && <p className="warnline" role="alert">{err}</p>}
      {locked && <div style={{ marginTop: 14 }}><p>{locked}</p><Paywall feature="data" title="Unlimited Truth Checks" compact /></div>}

      {r && (
        <div ref={out} className="tcout">
          {pt && <section className="card tchead"><small>What really happened</small><h2 className={pt.tone === "warn" ? "warntext" : pt.tone}>{pt.title}</h2><p>{pt.text}</p>
            <p className="small muted">Checked on real {r.past!.tf} candles. If one candle touched both, we count the loss.</p></section>}
          <section className="card tchead"><small>{base(r.tip.symbol)} {r.tip.side === "long" ? "buy" : "sell"} at {price(r.tip.entry ?? 0)}{r.guessed ? ` (no price in the tip, so we used the price ${r.past ? "at that time" : "now"})` : ""}</small>
            <h2 className={r.headline.tone === "warn" ? "warntext" : r.headline.tone === "down" ? "down" : ""}>{r.headline.text}</h2>
            <Scale r={r} /></section>
          <div className="tcgrid">
            <section className="card"><h3>Luck score</h3>
              <b className="tcnum">{p0(r.luck.win)}</b>
              <p>A <b>random</b> {r.tip.side === "long" ? "buy" : "sell"} with the same target and stop won this often.</p>
              <p className="small muted">{luckText(r.luck)}</p>
              <p className="small muted">From {r.luck.moments.toLocaleString()} starts on {base(r.tip.symbol)}, {new Date(r.luck.from).toLocaleDateString()} to {new Date(r.luck.to).toLocaleDateString()}. Neighbouring starts are alike, so read it as a rough number.</p>
            </section>
            {r.luck.similar && <section className="card"><h3>In moments like now</h3>
              <b className="tcnum">{p0(r.luck.similar.win)}</b>
              <p>The price is {r.luck.similar.above ? "above" : "below"} its 50-candle average now. In past moments like that, the target came before the stop this often.</p>
              <p className="small muted">{r.luck.similar.moments.toLocaleString()} starts. The past is a hint, not a promise.</p></section>}
            {r.leverage && <section className="card"><h3>Leverage danger</h3>
              <b className={`tcnum ${r.leverage.before_stop ? "down" : ""}`}>{p1(r.leverage.away)}</b>
              <p>At {r.tip.leverage}x, a move of about this size against you takes all the money in the trade.</p>
              <p className="small muted">{r.leverage.before_stop ? `That is before the stop-loss (${p1(r.sl)} away), so the stop can't protect you.` : `The stop-loss is ${p1(r.sl)} away, so it comes first.`} An estimate: each exchange is a little different.</p></section>}
            <section className="card"><h3>Whales now</h3>
              {!w ? <><p>See big buyers and sellers on every coin with the trial, Lite or Pro.</p><a className="linkbtn" href="#/pricing">See plans</a></>
                : w.trades === 0 ? <p>No big trades on {base(r.tip.symbol)} in the last {mins(w.minutes)}.</p>
                : <><p><b className="up">{usd(w.buy)}</b> bought and <b className="down">{usd(w.sell)}</b> sold in {w.trades} big trades.</p>
                  <div className="tcwh" aria-hidden="true"><i style={{ flexGrow: w.buy }} /><i style={{ flexGrow: w.sell }} /></div>
                  <p className="small muted">In the last {mins(w.minutes)}. It shows what they did, not what comes next.</p></>}</section>
          </div>
          <div className="row wrap" style={{ gap: 12, marginTop: 16 }}><button className="primary" style={{ width: "auto" }} onClick={() => void share()}>Share this result</button>{msg && <span className="small" role="status">{msg}</span>}</div>
        </div>
      )}
      <p className="small muted disclaimer">Truth Check looks only at the numbers in a tip, not at who wrote it. It is not financial advice and does not tell you to buy or sell. The text you paste is not saved.</p>
    </div>
  );
}

/** Target, entry and stop to scale: how much can be won against how much can be lost. */
function Scale({ r }: { r: Result }) {
  return (
    <div className="tcscale">
      <div><span>You can lose {p1(r.sl)}</span><span>You can win {p1(r.tp)}</span></div>
      <div className="tcbar" aria-hidden="true"><i style={{ flexGrow: r.sl * 1000 }} /><i style={{ flexGrow: r.tp * 1000 }} /></div>
      <small className="muted">To target 1, without leverage or fees</small>
    </div>
  );
}

/** The picture to post in a group: the tip's numbers and what they mean. Drawn here, so nothing is uploaded. */
async function card(r: Result): Promise<Blob> {
  await document.fonts?.ready;
  const W = 1080, H = 1080, c = document.createElement("canvas"); c.width = W; c.height = H;
  const x = c.getContext("2d")!;
  const col = { bg: tok("bg"), text: tok("text"), dim: tok("text-2"), up: tok("up"), down: tok("down"), warn: tok("warn"), box: tok("surface-2") };
  const font = (px: number, w = 600) => { x.font = `${w} ${px}px Inter, sans-serif`; };
  const wrap = (s: string, left: number, y: number, max: number, lh: number, lines = 5) => {
    let line = "", n = 0;
    for (const word of s.split(" ")) {
      if (line && x.measureText(`${line} ${word}`).width > max) { x.fillText(line, left, y); y += lh; line = word; if (++n >= lines - 1) break; } else line = line ? `${line} ${word}` : word;
    }
    x.fillText(line, left, y);
    return y + lh;
  };
  x.fillStyle = col.bg; x.fillRect(0, 0, W, H);
  x.fillStyle = col.text; font(38, 700); x.fillText("FlowRadar", 70, 108); x.fillStyle = col.dim; font(34); x.textAlign = "right"; x.fillText("Truth Check", W - 70, 108); x.textAlign = "left";
  font(36); x.fillText(`${base(r.tip.symbol)} ${r.tip.side === "long" ? "buy" : "sell"} ${price(r.tip.entry ?? 0)}  target ${price(r.tip.targets[0])}  stop ${price(r.tip.stop ?? 0)}${r.tip.leverage ? `  ${r.tip.leverage}x` : ""}`, 70, 200, W - 140);
  const pt = r.past ? pastText(r) : null;
  const tone = pt ? pt.tone : r.headline.tone;
  x.fillStyle = tone === "up" ? col.up : tone === "down" ? col.down : tone === "warn" ? col.warn : col.text; font(64, 700);
  const y = wrap(pt ? pt.title : r.headline.text, 70, 310, W - 140, 78);
  if (pt) { x.fillStyle = col.dim; font(36, 500); wrap(r.headline.text, 70, y, W - 140, 50, 3); }
  const box = (left: number, big: string, small: string, color: string) => {
    x.fillStyle = col.box; x.beginPath(); x.roundRect(left, 640, 455, 270, 28); x.fill();
    x.fillStyle = color; font(92, 700); x.fillText(big, left + 36, 755); x.fillStyle = col.dim; font(30, 500); wrap(small, left + 36, 812, 385, 40, 3);
  };
  box(70, p0(r.luck.win), "wins by pure luck with the same target and stop", col.warn);
  if (r.leverage) box(555, p1(r.leverage.away), `against you loses all the money at ${r.tip.leverage}x`, r.leverage.before_stop ? col.down : col.text);
  else box(555, p0(r.luck.need), "wins needed to make money after fees", col.text);
  x.fillStyle = col.text; font(36, 700); x.fillText("Check any tip: flowradar.dpdns.org", 70, 985);
  x.fillStyle = col.dim; font(26, 500); x.fillText(`Checked ${new Date().toLocaleDateString()}. Not financial advice.`, 70, 1028);
  return new Promise((ok, no) => c.toBlob((b) => (b ? ok(b) : no(new Error("no picture"))), "image/png"));
}
