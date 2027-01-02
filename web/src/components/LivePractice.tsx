import { useEffect, useState } from "react";
import { live, useLive } from "../store";
import { FocusModel } from "../focusModel";
import { newPaper, equity, openPnl, stats, type Paper } from "../replay";
import { freshPrint, paperFill } from "../practiceFill";
import type { Market } from "../types";
import { price } from "../format";
import Candles from "./Candles";

const money = (n:number) => n.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});

export default function LivePractice({market,symbol,interval,change}:{
  market:Market;symbol:string;interval:string;change:(tf:string)=>void;
}) {
  const key = "fr.practice.v1."+market+"."+symbol;
  const [account, setAccount] = useState<Paper>(() => {
    try {
      const p = JSON.parse(sessionStorage.getItem(key) || "null");
      if (p && Number.isFinite(p.cash) && Array.isArray(p.closed) && Array.isArray(p.fills)) return p;
    } catch { /* Storage is optional. */ }
    return newPaper();
  });
  const [size,setSize] = useState("100");
  const [error,warn] = useState("");
  const [model] = useState(() => new FocusModel());
  const [now,clock] = useState(Date.now);
  const connected = useLive(s=>s.status === "live");
  useEffect(()=>{
    const off = live.onFocus(m=>{
      if (m.market !== market || m.symbol !== symbol) return;
      if (m.type === "focus_init") model.init(m);
      else model.update(m);
    });
    live.watchFocus(market,symbol);
    const timer = window.setInterval(()=>clock(Date.now()),300);
    return ()=>{ off(); clearInterval(timer); live.watchFocus(null); };
  },[market,symbol,model]);
  const tick = model.trades[model.trades.length-1];
  const ready = connected && !model.error && freshPrint(tick,now);
  const pos = account.pos, result = stats(account);
  function save(next:Paper) {
    setAccount(next);
    warn("");
    try { sessionStorage.setItem(key,JSON.stringify(next)); }
    catch { warn("Storage unavailable. Leaving this view clears the account."); }
  }
  function fill(side:"buy"|"sell"|"close") {
    if (!ready || model.error || document.hidden || live.state.status !== "live") return;
    try { save(paperFill(account,market,side,Number(size),tick,Date.now())); }
    catch(e) { warn(e instanceof Error ? e.message : "Check your order."); }
  }
  return <>
    <div className="labLive">
      <div><Candles market={market} symbol={symbol} model={model} practice={{interval,change}}/></div>
      <aside className="deskTile">
        <div className="deskLine"><b>Paper account</b><small>{market} · USDT</small></div>
        <strong>{ready ? money(equity(account,tick[1])) : pos ? "—" : money(account.cash)}</strong>
        <div className="deskLine"><span>Last trade</span><b className="up">{ready ? price(tick[1]) : "Paused"}</b></div>
        {!ready && <small role="status">{model.error ? "Live feed unavailable for this market." : "Waiting for a live trade less than 10 seconds old."}</small>}
        {pos ? <>
          <div className="deskLine"><b>{pos.side.toUpperCase()}</b><span>{price(pos.qty)} @ {price(pos.entry)}</span></div>
          <div className="deskLine">Open P&L <b>{ready ? money(openPnl(account,tick[1])) : "—"}</b></div>
          <button disabled={!ready} onClick={()=>fill("close")}>Close paper position</button>
        </> : <>
          <label>Size in USDT<input type="number" min="1" max={account.cash} step="any" value={size} onChange={e=>setSize(e.target.value)}/></label>
          <div className="labActions">
            <button disabled={!ready} onClick={()=>fill("buy")}>Buy · Long</button>
            {market==="futures" && <button disabled={!ready} onClick={()=>fill("sell")}>Sell · Short</button>}
          </div>
        </>}
        {error && <span role="alert">{error}</span>}
        <small>Simulated at the last live trade with 0.05% slippage and 0.05% fee per fill. No leverage, funding or order book simulation. Chart history may use another venue.</small>
        <div className="deskLine">Closed P&L <b>{money(result.net)}</b></div>
        <div className="deskLine">Fees paid <b>{money(account.fees)}</b></div>
        <small>Separate 10,000 USDT per pair and market in this browser tab. Positions stay open until you close or reset.</small>
        <button onClick={()=>{if(window.confirm("Clear this pair’s paper position and history?")) save(newPaper());}}>Reset paper account</button>
      </aside>
    </div>
    <div className="deskTile">
      <div className="deskLine"><h3>Trade journal</h3><small>{result.trades} closed · {result.wins} wins</small></div>
      {!result.trades && <small>Close a paper position to see its entry, exit and net result here.</small>}
      {account.closed.slice().reverse().map((t,i)=><div className="deskLine" key={i}>
        <small>{new Date(t.t1*1000).toLocaleString()} · {t.side}</small>
        <span>{price(t.entry)} → {price(t.exit)}</span>
        <b className={t.pnl>=0?"up":"down"}>{money(t.pnl)} USDT</b>
      </div>)}
    </div>
  </>;
}
