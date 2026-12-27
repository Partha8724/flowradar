import type { IChartApi, ISeriesApi, Logical, SeriesAttachedParameter, Time } from "lightweight-charts";
import { fibonacci, liquidity, structure, trendlines, volumeProfile, zigzag, type Bar, type Id, type Line } from "./indicators";
import { indexAt, type Drawing, type Point } from "./drawings";
import { price } from "./format";
import { tok, tokA } from "./theme";

/** Price action, Fibonacci, volume profile and the Ichimoku cloud, drawn by the chart so they move with it. */
export class PaLayer {
  private chart: IChartApi | null = null;
  private series: ISeriesApi<"Candlestick"> | null = null;
  private redraw: (() => void) | null = null;
  private bars: Bar[] = [];
  private on = new Set<Id>();
  private cloud: { a: Line; b: Line } | null = null;

  attached(p: SeriesAttachedParameter<Time>) { this.chart = p.chart as IChartApi; this.series = p.series as ISeriesApi<"Candlestick">; this.redraw = p.requestUpdate; }
  detached() { this.chart = null; this.series = null; this.redraw = null; }
  set(bars: Bar[], on: Set<Id>, cloud: { a: Line; b: Line } | null) { this.bars = bars; this.on = on; this.cloud = cloud; this.redraw?.(); }
  private mine: Drawing[] = [];
  private pending: Point | null = null;
  private step = 900;
  draws(list: Drawing[], pending: Point | null, step: number) { this.mine = list; this.pending = pending; this.step = step; this.redraw?.(); }
  updateAllViews() { /* everything is read while drawing */ }
  paneViews() {
    const draw = (g: CanvasRenderingContext2D, W: number) => this.draw(g, W);
    return [{ zOrder: () => "top" as const, renderer: () => ({ draw: (t: { useMediaCoordinateSpace: (f: (s: { context: CanvasRenderingContext2D; mediaSize: { width: number; height: number } }) => void) => void }) => t.useMediaCoordinateSpace((s) => draw(s.context, s.mediaSize.width)) }) }];
  }

  private draw(g: CanvasRenderingContext2D, W: number) {
    const s = this.series, ch = this.chart, b = this.bars;
    if (!s || !ch || !b.length) return;
    const X = (i: number) => ch.timeScale().logicalToCoordinate(i as Logical) as number | null;
    const Y = (p: number) => s.priceToCoordinate(p) as number | null;
    const line = (x1: number | null, y1: number | null, x2: number | null, y2: number | null, color: string, width = 1, dash: number[] = []) => {
      if (x1 === null || y1 === null || x2 === null || y2 === null) return;
      g.strokeStyle = color; g.lineWidth = width; g.setLineDash(dash); g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); g.setLineDash([]);
    };
    const taken: [number, number, number][] = []; // label centre x, centre y, half width
    const text = (t: string, x: number | null, y: number | null, color: string, below = false) => {
      if (x === null || y === null) return;
      g.font = "700 11px Inter, sans-serif"; g.textAlign = "center"; g.textBaseline = below ? "top" : "bottom";
      const cy = y + (below ? 9 : -9), half = g.measureText(t).width / 2;
      if (taken.some(([ox, oy, oh]) => Math.abs(ox - x) < half + oh + 3 && Math.abs(oy - cy) < 12)) return; // never write over another label
      taken.push([x, cy, half]);
      g.lineWidth = 3; g.strokeStyle = tok("bg"); g.strokeText(t, x, y + (below ? 3 : -3)); g.fillStyle = color; g.fillText(t, x, y + (below ? 3 : -3));
    };
    g.save();
    const times = b.map((x) => x.t), xt = (t: number) => X(indexAt(times, t, this.step));
    for (const d of this.mine) {
      if (d.kind === "level") { const y = Y(d.p); line(0, y, W, y, tok("accent"), 1.5); text(price(d.p), 40, y, tok("accent")); }
      else line(xt(d.a.t), Y(d.a.p), xt(d.b.t), Y(d.b.p), tok("accent"), 2);
    }
    if (this.pending) { const x = xt(this.pending.t), y = Y(this.pending.p); if (x !== null && y !== null) { g.fillStyle = tok("accent"); g.beginPath(); g.arc(x, y, 4, 0, 7); g.fill(); } }
    if (b.length < 20) { g.restore(); return; }
    if (this.on.has("ichimoku") && this.cloud) {
      const { a, b: bb } = this.cloud;
      for (let i = 1; i < a.length; i++) {
        if (a[i - 1] === null || bb[i - 1] === null || a[i] === null || bb[i] === null) continue;
        const x1 = X(i - 1), x2 = X(i), p = [Y(a[i - 1]!), Y(a[i]!), Y(bb[i]!), Y(bb[i - 1]!)];
        if (x1 === null || x2 === null || p.some((v) => v === null)) continue;
        g.fillStyle = tokA(a[i]! >= bb[i]! ? "up" : "down", 0.14);
        g.beginPath(); g.moveTo(x1, p[0]!); g.lineTo(x2, p[1]!); g.lineTo(x2, p[2]!); g.lineTo(x1, p[3]!); g.fill();
      }
    }
    if (this.on.has("profile")) {
      const rows = volumeProfile(b.slice(-200)), most = Math.max(...rows.map((r) => r.volume), 1), wide = Math.min(W * 0.18, 180);
      for (const r of rows) {
        const y1 = Y(r.hi), y2 = Y(r.lo);
        if (y1 === null || y2 === null) continue;
        g.fillStyle = r.volume === most ? tokA("warn", 0.5) : tokA("text", 0.13);
        g.fillRect(0, y1 + 1, (r.volume / most) * wide, Math.max(1, y2 - y1 - 2));
      }
    }
    if (this.on.has("fib")) {
      const f = fibonacci(b);
      if (f) for (const [r, p] of f.levels) {
        const x = X(f.from), y = Y(p);
        line(x, y, W, y, tokA("warn", r === 0.5 || r === 0.618 ? 0.8 : 0.4), 1, [2, 3]);
        text(`Fib ${r}`, x === null ? null : Math.max(x, 0) + 26, y, tok("warn"));
      }
    }
    if (this.on.has("liquidity")) for (const l of liquidity(b)) {
      const y = Y(l.price), col = l.high ? "down" : "up", end = l.swept === null ? X(b.length - 1) : X(l.swept);
      line(X(l.i), y, end, y, tokA(col, l.swept === null ? 0.85 : 0.5), 1.5, [6, 4]);
      if (l.swept === null) text(l.high ? "Buy-side liquidity" : "Sell-side liquidity", end === null ? null : end - 60, y, tok(col), !l.high);
      else text("Sweep", end, Y(l.high ? b[l.swept].h : b[l.swept].l), tok("warn"), !l.high);
    }
    if (this.on.has("structure")) {
      const z = zigzag(b);
      for (let i = 1; i < z.length; i++) line(X(z[i - 1].i), Y(z[i - 1].price), X(z[i].i), Y(z[i].price), tokA("text", 0.35), 1);
      for (const e of structure(b).slice(-8)) {
        const y = Y(e.price), x1 = X(e.from), x2 = X(e.to), col = e.up ? "up" : "down";
        line(x1, y, x2, y, tok(col), 1.2, e.kind === "CHoCH" ? [] : [3, 3]);
        text(e.kind, x1 === null || x2 === null ? null : (x1 + x2) / 2, y, tok(col), !e.up);
      }
    }
    if (this.on.has("trendlines")) for (const t of trendlines(b)) {
      const slope = (t.b.price - t.a.price) / (t.b.i - t.a.i), endI = t.broken ? t.end : b.length + 8;
      const col = t.a.high ? "down" : "up";
      line(X(t.a.i), Y(t.a.price), X(endI), Y(t.a.price + slope * (endI - t.a.i)), tok(col), 2);
      if (t.broken) text("Line broken", X(t.end), Y(t.a.price + slope * (t.end - t.a.i)), tok("warn"));
    }
    g.restore();
  }
}
