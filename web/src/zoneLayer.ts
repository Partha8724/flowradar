import type { IChartApi, ISeriesApi, SeriesAttachedParameter, Time } from "lightweight-charts";
import {evidence} from "./levelMap";
import { price, usd } from "./format";
import { tok, tokA } from "./theme";
import { type Win, type ZoneAnswer, type ZoneDef, type ZoneFlow } from "./zones";

const n0 = (n: number) => n.toLocaleString("en-US");

/** The live numbers of one zone, in the words shown on the chart. */
export function zoneWords(f: ZoneFlow | undefined, w: Win): { buys: string; sells: string; none: boolean } {
  const s = f?.win[w];
  if (!s || !s.trades) return { buys: "", sells: "", none: true };
  if (s.buys === null || s.sells === null) return { buys: `${usd(s.buy)} bought`, sells: `${usd(s.sell)} sold`, none: false }; // the split of an older part is not known
  return { buys: `${n0(s.buys)} buys ${usd(s.buy)}`, sells: `${n0(s.sells)} sells ${usd(s.sell)}`, none: false };
}

/** Pushes labels apart so none covers another; keeps their order from top to bottom. */
export function spread(ys: number[], gap: number, top: number, bottom: number): number[] {
  const at = ys.map((y, i) => ({ y: Math.min(Math.max(y, top), bottom), i })).sort((a, b) => a.y - b.y);
  for (let k = 1; k < at.length; k++) at[k].y = Math.max(at[k].y, at[k - 1].y + gap);
  let limit = bottom;
  for (let k = at.length - 1; k >= 0; k--) { at[k].y = Math.min(at[k].y, limit); limit = at[k].y - gap; }
  const out: number[] = [];
  at.forEach((x) => { out[x.i] = x.y; });
  return out;
}

/** Zones with their live buys and sells, drawn by the chart itself, so they move with it. Attach to a candle series. */
export class ZoneLayer {
  private chart: IChartApi | null = null;
  private series: ISeriesApi<"Candlestick"> | null = null;
  private redraw: (() => void) | null = null;
  private zones: ZoneDef[] = [];
  private flow: ZoneAnswer | null = null;
  private win: Win = "5m";
  private focus=-1;
  labels = true;
  constructor(private big = false) {}

  attached(p: SeriesAttachedParameter<Time>) { this.chart = p.chart as IChartApi; this.series = p.series as ISeriesApi<"Candlestick">; this.redraw = p.requestUpdate; }
  detached() { this.chart = null; this.series = null; this.redraw = null; }
  set(zones: ZoneDef[], flow: ZoneAnswer | null, win: Win,focus=-1) { this.focus=focus; this.zones = zones; this.flow = flow; this.win = win; this.redraw?.(); }
  updateAllViews() { /* everything is read while drawing */ }
  paneViews() {
    const draw = (g: CanvasRenderingContext2D, W: number, H: number) => this.draw(g, W, H);
    return [{
      zOrder: () => "top" as const,
      renderer: () => ({ draw: (t: { useMediaCoordinateSpace: (f: (s: { context: CanvasRenderingContext2D; mediaSize: { width: number; height: number } }) => void) => void }) => t.useMediaCoordinateSpace((s) => draw(s.context, s.mediaSize.width, s.mediaSize.height)) }),
    }];
  }

  /** One short name per zone at the right edge, so the candles stay easy to see. A tag that would cover another is left out. */
  private tags(g: CanvasRenderingContext2D, W: number, items: { z: ZoneDef; f: ZoneFlow | undefined; y1: number; y2: number }[]) {
    const taken: number[] = [];
    g.textBaseline = "middle"; g.textAlign = "right"; g.font = "700 11px Inter, sans-serif";
    for (const { z, f, y1, y2 } of items) {
      const y = (y1 + y2) / 2;
      const p=f&&this.flow&&evidence(this.flow,f,this.win).oi?f.pos?.[this.win]:null, chosen=this.zones[this.focus]===z;
      if((chosen||W>540) && p && p.long_pressure!=null && p.short_pressure!=null && W>240 && !taken.some(o=>Math.abs(o-y)<33)){
        const left="L ≈"+usd(p.new_long), right="S ≈"+usd(p.new_short);
        const mid=W-12-g.measureText(right).width;
        g.fillStyle=tokA("bg",.92);g.fillRect(mid-g.measureText(left).width-15,y+8,W-mid+g.measureText(left).width+15,18);
        g.fillStyle=tok("up");g.fillText(left,mid-4,y+17);g.fillStyle=tok("down");g.fillText(right,W-4,y+17);
        taken.push(y+17);
      }
      if (taken.some((o) => Math.abs(o - y) < 16)) continue;
      taken.push(y);
      const tLabel = `#${this.zones.indexOf(z)+1} ${z.label} · ${price((z.lo+z.hi)/2)}`;
      g.lineWidth = 3; g.strokeStyle = tok("bg"); g.strokeText(tLabel, W - 4, y);
      g.fillStyle = tok(z.kind === "up" ? "up" : z.kind === "down" ? "down" : z.kind === "warn" ? "warn" : "text"); g.fillText(tLabel, W - 4, y);
    }
    g.textAlign = "left";
  }

  private draw(g: CanvasRenderingContext2D, W: number, H: number) {
    const s = this.series, ch = this.chart;
    if (!s || !ch || !this.zones.length) return;
    const small = !this.big || W < 560, tiny = W < 420 || H < 260;
    const items = this.zones.map((z, i) => ({ z, f: this.flow?.zones[i], y1: s.priceToCoordinate(z.hi), y2: s.priceToCoordinate(z.lo) }))
      .filter((x): x is typeof x & { y1: NonNullable<typeof x.y1>; y2: NonNullable<typeof x.y2> } => x.y1 !== null && x.y2 !== null && x.y2 > 0 && x.y1 < H * 0.9);
    const col = (z: ZoneDef, a: number) => tokA(z.kind === "up" ? "up" : z.kind === "down" ? "down" : z.kind === "warn" ? "warn" : "text", a);
    g.save();
    const chosen=this.zones[this.focus];
    items.sort((a,b)=>Number(b.z===chosen)-Number(a.z===chosen));
    for (const { z, f, y1, y2 } of items) {
      const x0 = z.t ? Math.max(0, ch.timeScale().timeToCoordinate((z.t / 1000) as Time) ?? 0) : 0, h = Math.max(3, y2 - y1);
      if(z.anchor){
        const [from,p,to]=z.anchor;
        const left=ch.timeScale().timeToCoordinate(from/1000 as Time), right=ch.timeScale().timeToCoordinate(to/1000 as Time), y=s.priceToCoordinate(p);
        if(left!==null&&right!==null&&y!==null){
          g.beginPath();g.moveTo(left,y);g.lineTo(right,(y1+y2)/2);g.strokeStyle=col(z,.95);g.lineWidth=2;g.stroke();
        }
      }
      g.fillStyle = col(z, z===chosen ? 0.33 : f?.inside ? 0.2 : 0.09);
      g.fillRect(x0, y1, W - x0, h);
      g.fillStyle = col(z, 0.8);
      g.fillRect(x0, y1, W - x0, 1); g.fillRect(x0, y1 + h - 1, W - x0, 1);
    }
    const active=items.find(x=>x.z===chosen);
    if(active){
      g.save();g.setLineDash([5,4]);g.lineWidth=1.5;g.strokeStyle=tok("accent");
      g.strokeRect(1,active.y1,W-2,Math.max(3,active.y2-active.y1));g.restore();
    }
    if (!this.labels) { this.tags(g, W, items); g.restore(); return; }
    // labels: the nearest zones only, on the right, never on top of each other
    const hasPos = !small && items.some((x) => x.f?.pos);
    const two = !small, lh = hasPos ? 64 : two ? 46 : 20;
    const capacity=Math.max(1,Math.floor((H*(two ? .86 : .8)-8)/(lh+4)));
    const rows=items.slice(0,Math.min(capacity,tiny?4:small?5:hasPos?7:8));
    const ys = spread(rows.map(({ y1, y2 }) => (y1 + y2) / 2), lh + 4, lh / 2 + 4, H * (two ? 0.86 : 0.8) - lh / 2);
    g.textBaseline = "middle";
    rows.forEach(({ z, f }, i) => {
      const w = zoneWords(f, this.win), y = ys[i], name = "#"+(this.zones.indexOf(z)+1)+" "+(small ? z.label.replace("Order block", "Block") : z.label);
      const f1 = `700 ${two ? 13 : 11}px Inter, sans-serif`, f2 = `700 ${two ? 15 : 11}px Inter, sans-serif`;
      const quiet = small ? "" : f?.last ? "no trades in this time" : "price not here yet"; // small charts: the name is enough
      const s1 = f?.win[this.win], short = s1 && s1.buys !== null && s1.sells !== null;
      const b = tiny && short ? `${n0(s1.buys!)} buys` : w.buys, q = tiny && short ? `${n0(s1.sells!)} sells` : w.sells;
      g.font = f1; const range = two ? `${price(z.lo)} to ${price(z.hi)}` : "", wName = g.measureText(name).width, wRange = two ? g.measureText(range).width : 0;
      g.font = f2; const wb = g.measureText(b).width, ws = g.measureText(q).width, dot = two ? 18 : 10;
      g.font = f1; const wq = g.measureText(quiet).width;
      if (tiny && w.none && z!==chosen) return; // a phone shows only zones where something happens
      const line2 = w.none ? wq : wb + dot + ws;
      const p = hasPos && f && this.flow && evidence(this.flow,f,this.win).oi ? f.pos?.[this.win] : null;
      const l3 = p && p.long_pressure!=null && p.short_pressure!=null
        ? [`Long ≈${usd(p.new_long)}`, `Short ≈${usd(p.new_short)}`, "Est."] : [];
      g.font = f1; const w3 = l3.map((t) => g.measureText(t).width), line3 = l3.length ? w3[0] + w3[1] + w3[2] + 28 : 0;
      const bw = (two ? Math.max(wName + 12 + wRange, line2, line3) : wName + (line2 ? 10 + line2 : 0)) + 20, x = small ? 4 : Math.max(4, W - bw - 8); // a small chart keeps the newest candles clear
      g.fillStyle = tokA("bg", 0.9); g.strokeStyle = col(z, f?.inside ? 1 : 0.6); g.lineWidth = f?.inside ? 2 : 1;
      if(z===chosen){g.strokeStyle=tok("accent");g.lineWidth=2;}
      g.beginPath();g.moveTo(small?x+bw:x,y);g.lineTo(small?x+bw+12:x-14,(rows[i].y1+rows[i].y2)/2);g.stroke();
      g.beginPath(); g.roundRect(x, y - lh / 2, bw, lh, two ? 10 : 6); g.fill(); g.stroke();
      const yA = hasPos ? y - 20 : two ? y - 11 : y, yB = hasPos ? y + 1 : two ? y + 10 : y; let xB = x + 10;
      g.font = f1; g.fillStyle = col(z, 1); g.fillText(name, x + 10, yA);
      if (two) { g.fillStyle = tok("text-2"); g.fillText(range, x + 22 + wName, yA); } else xB = x + 20 + wName;
      if (l3.length) {
        const yC = y + 21; g.font = f1;
        g.fillStyle = tok("up"); g.fillText(l3[0], x + 10, yC);
        g.fillStyle = tok("down"); g.fillText(l3[1], x + 22 + w3[0], yC);
        g.fillStyle=tok("text-2");g.fillText(l3[2], x + 38 + w3[0] + w3[1],yC);
      }
      if (w.none) { g.fillStyle = tok("text-3"); g.fillText(quiet, xB, yB); return; }
      g.font = f2; g.fillStyle = tok("up"); g.fillText(b, xB, yB); g.fillStyle = tok("down"); g.fillText(q, xB + wb + dot, yB);
    });
    g.restore();
  }
}
