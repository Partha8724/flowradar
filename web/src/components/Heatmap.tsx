import { useEffect, useRef, useState } from "react";
import type { FocusModel } from "../focusModel";
import { price as fmtPrice, qty as fmtQty, usd } from "../format";
import { Icon } from "./Icon";
import { tok, tokA } from "../theme";

/*
  Money heatmap
  - each column = one second, each row = one price band
  - green = buy orders waiting (bids), red = sell orders waiting (asks); brighter = more money
  - bubbles = market orders that actually traded
  - wheel / pinch = zoom price, shift+wheel or the time buttons = zoom time, drag = move, double-click = back to live
*/

const AXIS_W = 78;
const PROFILE_W = 70; // live depth bars next to the price axis
const TIME_H = 22;
const ROW_PX = 3;
const TIME_STEPS = [60, 120, 300, 600, 900];
const BG = [7, 8, 11];

function ramp(stops: [number, number[]][]): Uint8ClampedArray {
  const out = new Uint8ClampedArray(256 * 3);
  for (let i = 0; i < 256; i++) {
    const t = i / 255;
    let k = 0;
    while (k < stops.length - 2 && t > stops[k + 1][0]) k++;
    const [t0, c0] = stops[k];
    const [t1, c1] = stops[k + 1];
    const f = Math.min(1, Math.max(0, (t - t0) / (t1 - t0)));
    for (let j = 0; j < 3; j++) out[i * 3 + j] = c0[j] + (c1[j] - c0[j]) * f;
  }
  return out;
}
const BID_PAL = ramp([[0, BG], [0.18, [6, 46, 28]], [0.5, [20, 150, 70]], [0.8, [31, 199, 126]], [1, [215, 255, 225]]]);
const ASK_PAL = ramp([[0, BG], [0.18, [56, 12, 14]], [0.5, [176, 40, 36]], [0.8, [242, 73, 92]], [1, [255, 222, 216]]]);
const cssGrad = (p: Uint8ClampedArray) =>
  `linear-gradient(90deg, ${[0, 64, 128, 192, 255].map((k) => `rgb(${p[k * 3]},${p[k * 3 + 1]},${p[k * 3 + 2]})`).join(",")})`;

interface View {
  halfPct: number; // price half range in % of mid
  center: number | null; // null = follow price
  viewSec: number; // seconds visible
  panSec: number; // 0 = live edge
}
interface Hover { x: number; y: number }
interface Frame {
  lo: number; hi: number; firstSec: number; cols: number; rows: number; plotW: number; plotH: number;
  bid: Float32Array; ask: Float32Array;
}

export interface LiqBand { lo: number; hi: number; score: number; vol_usd?: number }

export default function Heatmap({ model, base = "", rangePct, whaleUsd, realOnly = true, persistSec = 10, liquidity }: {
  model: FocusModel; base?: string; rangePct: number; whaleUsd: number; realOnly?: boolean; persistSec?: number;
  liquidity?: LiqBand[]; // estimated high-liquidity zones (stops, liquidations, traded volume) drawn in amber
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const tip = useRef<HTMLDivElement>(null);
  const view = useRef<View>({ halfPct: rangePct, center: null, viewSec: 300, panSec: 0 });
  const hover = useRef<Hover | null>(null);
  const frame = useRef<Frame | null>(null);
  const dirty = useRef(true);
  const opts = useRef({ whaleUsd, realOnly, persistSec, base, liquidity });
  opts.current = { whaleUsd, realOnly, persistSec, base, liquidity };
  const [scaleUsd, setScaleUsd] = useState(0);
  const [live, setLive] = useState(true);
  const [expanded, setExpanded] = useState(false);
  const [viewSec, setViewSec] = useState(300);

  // range buttons outside the canvas reset the zoom
  useEffect(() => {
    view.current.halfPct = rangePct;
    view.current.center = null;
    dirty.current = true;
    setLive(view.current.panSec === 0);
  }, [rangePct]);
  useEffect(() => { dirty.current = true; }, [realOnly, persistSec, whaleUsd, expanded, liquidity]);
  useEffect(() => {
    if (!expanded) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && setExpanded(false);
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [expanded]);

  const changed = () => {
    dirty.current = true;
    const v = view.current;
    setLive(v.center === null && v.panSec === 0);
    setViewSec(v.viewSec);
  };
  const zoomPrice = (factor: number, anchorY?: number) => {
    const v = view.current, f = frame.current;
    const mid = model.mid();
    if (!mid) return;
    const nh = Math.min(10, Math.max(0.01, v.halfPct * factor));
    if (f && anchorY !== undefined) {
      // keep the price under the cursor in place
      const p = f.hi - (anchorY / f.plotH) * (f.hi - f.lo);
      const c = (f.lo + f.hi) / 2;
      v.center = p + (c - p) * (nh / v.halfPct);
    }
    v.halfPct = nh;
    changed();
  };
  const zoomTime = (dir: 1 | -1) => {
    const v = view.current;
    const i = TIME_STEPS.indexOf(v.viewSec);
    v.viewSec = TIME_STEPS[Math.min(TIME_STEPS.length - 1, Math.max(0, (i < 0 ? 2 : i) + dir))];
    v.panSec = Math.min(v.panSec, Math.max(0, model.maxColumns - v.viewSec));
    changed();
  };
  const setTime = (t: number) => {
    view.current.viewSec = t;
    view.current.panSec = Math.min(view.current.panSec, Math.max(0, model.maxColumns - t));
    changed();
  };
  const goLive = () => {
    view.current.center = null;
    view.current.panSec = 0;
    changed();
  };
  const reset = () => {
    view.current = { halfPct: rangePct, center: null, viewSec: 300, panSec: 0 };
    changed();
  };

  // pointer + wheel interaction
  useEffect(() => {
    const cv = ref.current;
    if (!cv) return;
    const pts = new Map<number, { x: number; y: number }>();
    let drag: null | { x: number; y: number; center: number; pan: number } = null;
    let pinch: null | { d: number; half: number } = null;
    const local = (e: PointerEvent | WheelEvent | MouseEvent) => {
      const r = cv.getBoundingClientRect();
      return { x: e.clientX - r.left, y: e.clientY - r.top };
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
        zoomTime((e.deltaY || e.deltaX) > 0 ? 1 : -1);
        return;
      }
      zoomPrice(Math.exp(e.deltaY * 0.0015), local(e).y);
    };
    const onDown = (e: PointerEvent) => {
      cv.setPointerCapture(e.pointerId);
      pts.set(e.pointerId, local(e));
      const f = frame.current;
      if (pts.size === 2) {
        const [a, b] = [...pts.values()];
        pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), half: view.current.halfPct };
        drag = null;
      } else if (f) {
        drag = { ...local(e), center: (f.lo + f.hi) / 2, pan: view.current.panSec };
      }
    };
    const onMove = (e: PointerEvent) => {
      const p = local(e);
      if (pts.has(e.pointerId)) pts.set(e.pointerId, p);
      const f = frame.current;
      if (pinch && pts.size === 2) {
        const [a, b] = [...pts.values()];
        const d = Math.hypot(a.x - b.x, a.y - b.y);
        if (d > 10) {
          view.current.halfPct = Math.min(10, Math.max(0.01, (pinch.half * pinch.d) / d));
          changed();
        }
        return;
      }
      if (drag && f && pts.size === 1) {
        const dy = p.y - drag.y, dx = p.x - drag.x;
        if (Math.abs(dy) > 2 || Math.abs(dx) > 2) {
          view.current.center = drag.center + (dy / f.plotH) * (f.hi - f.lo);
          const secPerPx = view.current.viewSec / f.plotW;
          view.current.panSec = Math.round(Math.min(Math.max(0, model.maxColumns - view.current.viewSec), Math.max(0, drag.pan + dx * secPerPx)));
          hover.current = null;
          changed();
        }
        return;
      }
      if (e.pointerType === "mouse" || pts.size === 0) {
        hover.current = p;
        dirty.current = true;
      }
    };
    const onUp = (e: PointerEvent) => {
      pts.delete(e.pointerId);
      if (pts.size < 2) pinch = null;
      if (pts.size === 0) drag = null;
    };
    const onLeave = () => {
      hover.current = null;
      dirty.current = true;
    };
    const onDbl = () => goLive();
    cv.addEventListener("wheel", onWheel, { passive: false });
    cv.addEventListener("pointerdown", onDown);
    cv.addEventListener("pointermove", onMove);
    cv.addEventListener("pointerup", onUp);
    cv.addEventListener("pointercancel", onUp);
    cv.addEventListener("pointerleave", onLeave);
    cv.addEventListener("dblclick", onDbl);
    return () => {
      cv.removeEventListener("wheel", onWheel);
      cv.removeEventListener("pointerdown", onDown);
      cv.removeEventListener("pointermove", onMove);
      cv.removeEventListener("pointerup", onUp);
      cv.removeEventListener("pointercancel", onUp);
      cv.removeEventListener("pointerleave", onLeave);
      cv.removeEventListener("dblclick", onDbl);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [model]);

  // render loop: only redraws when data or the view changed
  useEffect(() => {
    let raf = 0;
    let lastVersion = -1;
    let lastSize = "";
    let lastSec = 0;
    let lastScale = 0;
    let lastDraw = 0;
    const off = document.createElement("canvas");
    const draw = () => {
      raf = requestAnimationFrame(draw);
      const cv = ref.current;
      if (!cv) return;
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const W = cv.clientWidth, H = cv.clientHeight;
      const size = `${W}x${H}x${dpr}`;
      const nowSec = Math.floor(Date.now() / 1000);
      if (model.version === lastVersion && size === lastSize && !dirty.current && nowSec === lastSec) return;
      // new data alone redraws at most 4 times a second (each redraw paints the whole map); dragging, zoom and hover stay instant
      const t = performance.now();
      if (!dirty.current && size === lastSize && nowSec === lastSec && t - lastDraw < 250) return;
      lastDraw = t;
      lastVersion = model.version;
      lastSize = size;
      lastSec = nowSec;
      dirty.current = false;
      if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) {
        cv.width = Math.round(W * dpr);
        cv.height = Math.round(H * dpr);
      }
      const ctx = cv.getContext("2d")!;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = `rgb(${BG.join(",")})`;
      ctx.fillRect(0, 0, W, H);

      const showProfile = W > 520;
      const profW = showProfile ? PROFILE_W : 0;
      const plotW = W - AXIS_W - profW;
      const plotH = H - TIME_H;
      const v = view.current;
      const mid = model.mid();
      if (!mid || model.columns.length === 0) {
        ctx.fillStyle = tok("text-3");
        ctx.font = "500 13px Inter Variable, system-ui";
        ctx.textAlign = "center";
        ctx.fillText(model.columns.length ? "Building heatmap…" : "Connecting to the live order book…", W / 2, H / 2);
        ctx.textAlign = "left";
        if (tip.current) tip.current.style.opacity = "0";
        return;
      }
      const center = v.center ?? mid;
      const half = (mid * v.halfPct) / 100;
      const lo = center - half, hi = center + half;
      // when the page just opened there is little history: fit what we have instead of a mostly empty chart
      const span = nowSec - (model.columns[0]?.sec ?? nowSec);
      const cols = v.panSec === 0 ? Math.min(v.viewSec, Math.max(60, span + 15)) : v.viewSec;
      const rows = Math.max(20, Math.floor(plotH / ROW_PX));
      const step = (hi - lo) / rows;
      const lastCol = nowSec - v.panSec;
      const firstSec = lastCol - cols + 1;
      const colW = plotW / cols;
      const xOf = (sec: number) => (sec - firstSec + 0.5) * colW;
      const yOf = (p: number) => plotH - ((p - lo) / (hi - lo)) * plotH;

      // ---- aggregate resting money per (second, price band), per side
      const bid = new Float32Array(cols * rows);
      const ask = new Float32Array(cols * rows);
      const src = model.columns;
      let ci = 0;
      while (ci < src.length && src[ci].sec < firstSec - 5) ci++;
      let cur: (typeof src)[number] | null = null;
      for (let c = 0; c < cols; c++) {
        const sec = firstSec + c;
        while (ci < src.length && src[ci].sec <= sec) cur = src[ci++];
        if (!cur || sec - cur.sec > 5) continue;
        const add = (flat: number[], g: Float32Array) => {
          for (let i = 0; i < flat.length; i += 2) {
            const p = flat[i];
            if (p < lo || p >= hi) continue;
            g[c * rows + Math.floor((p - lo) / step)] += p * flat[i + 1];
          }
        };
        add(cur.bids, bid);
        add(cur.asks, ask);
      }
      // scale = 99th percentile so one giant order does not wash out the rest
      const nz: number[] = [];
      for (let i = 0; i < bid.length; i++) {
        if (bid[i] > 0) nz.push(bid[i]);
        if (ask[i] > 0) nz.push(ask[i]);
      }
      let scale = 0;
      if (nz.length) {
        nz.sort((a, b) => a - b);
        scale = nz[Math.floor(nz.length * 0.99)] || nz[nz.length - 1];
      }
      if (scale > 0 && opts.current.realOnly) {
        // Real orders only: a big amount must stay at the same price for persistSec seconds.
        const big = scale * 0.15, need = opts.current.persistSec;
        for (const g of [bid, ask]) {
          for (let r = 0; r < rows; r++) {
            let start = -1;
            for (let c = 0; c <= cols; c++) {
              const isBig = c < cols && g[c * rows + r] >= big;
              if (isBig && start < 0) start = c;
              if (!isBig && start >= 0) {
                if (c - start < need) for (let k = start; k < c; k++) g[k * rows + r] = Math.min(g[k * rows + r], big * 0.3);
                start = -1;
              }
            }
          }
        }
      }
      frame.current = { lo, hi, firstSec, cols, rows, plotW, plotH, bid, ask };
      if (scale > 0 && Math.abs(scale - lastScale) / scale > 0.15) {
        lastScale = scale;
        setScaleUsd(scale);
      }

      if (scale > 0) {
        if (off.width !== cols || off.height !== rows) {
          off.width = cols;
          off.height = rows;
        }
        const octx = off.getContext("2d")!;
        const img = octx.createImageData(cols, rows);
        const d = img.data;
        for (let c = 0; c < cols; c++) {
          for (let r = 0; r < rows; r++) {
            const i = c * rows + r;
            const b = bid[i], a = ask[i];
            const o = ((rows - 1 - r) * cols + c) * 4;
            let pal = BID_PAL, val = b;
            if (a > b) { pal = ASK_PAL; val = a; }
            const k = val > 0 ? Math.min(255, Math.floor(Math.sqrt(val / scale) * 255)) : 0;
            d[o] = pal[k * 3];
            d[o + 1] = pal[k * 3 + 1];
            d[o + 2] = pal[k * 3 + 2];
            d[o + 3] = 255;
          }
        }
        octx.putImageData(img, 0, 0);
        ctx.imageSmoothingEnabled = colW > 2 ? false : true;
        ctx.drawImage(off, 0, 0, plotW, plotH);
      }

      // ---- grid lines
      ctx.strokeStyle = tokA("text", 0.05);
      ctx.lineWidth = 1;
      const ticks = 8;
      for (let i = 1; i < ticks; i++) {
        const y = Math.round((plotH * i) / ticks) + 0.5;
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(plotW, y); ctx.stroke();
      }

      // ---- estimated high-liquidity zones: an amber glow across the map and a heat strip on the left edge
      const liq = opts.current.liquidity;
      if (liq && liq.length) {
        ctx.save();
        ctx.font = "600 10px Inter Variable, system-ui";
        const labelYs: number[] = [];
        for (const b of [...liq].sort((a, c) => c.score - a.score)) {
          if (b.score < 0.15 || b.hi < lo || b.lo > hi) continue;
          const y1 = Math.max(0, yOf(Math.min(b.hi, hi))), y2 = Math.min(plotH, yOf(Math.max(b.lo, lo)));
          const hh = Math.max(2, y2 - y1);
          if (b.score >= 0.4) {
            // zoomed in close, one zone can be taller than the view: then only its edges, not a wash over the orders
            if (hh <= plotH * 0.35) {
              ctx.fillStyle = tokA("liq", 0.05 + 0.12 * b.score * b.score);
              ctx.fillRect(0, y1, plotW, hh);
            }
            ctx.strokeStyle = tokA("liq", 0.25 + 0.4 * b.score);
            ctx.setLineDash([4, 4]);
            ctx.strokeRect(0.5, y1 + 0.5, plotW - 1, hh - 1);
            ctx.setLineDash([]);
            const ly = y1 > 2 ? y1 + 12 : y2 < plotH - 2 ? y2 - 5 : -1; // on a visible edge, never under the buttons
            if (labelYs.length < 2 && hh >= 6 && ly > 44 && labelYs.every((v) => Math.abs(v - ly) > 20)) {
              // real amounts only: orders waiting in the live book inside the zone now, and money traded at these prices
              const book = src.length ? src[src.length - 1] : null;
              let waiting = 0;
              if (book) for (const flat of [book.bids, book.asks]) for (let i = 0; i < flat.length; i += 2) if (flat[i] >= b.lo && flat[i] < b.hi) waiting += flat[i] * flat[i + 1];
              const parts = ["High liquidity"];
              if (waiting > 0) parts.push(`${usd(waiting)} waiting`);
              if (b.vol_usd) parts.push(`${usd(b.vol_usd)} traded`);
              const text = parts.join(" · ");
              const tw = ctx.measureText(text).width, tx = 14;
              ctx.fillStyle = tokA("bg", 0.85);
              roundRect(ctx, tx - 6, ly - 12, tw + 12, 17, 8);
              ctx.fill();
              ctx.fillStyle = tokA("liq", 0.95);
              ctx.fillText(text, tx, ly);
              labelYs.push(ly);
            }
          }
          ctx.fillStyle = tokA("liq", 0.2 + 0.8 * b.score);
          ctx.fillRect(0, y1, 6, hh);
        }
        ctx.restore();
      }

      // ---- price line
      const series = model.cvdSeries().filter((p) => p[0] >= firstSec && p[0] <= lastCol && p[1] > 0);
      if (series.length > 1) {
        ctx.save();
        ctx.shadowColor = tokA("text", 0.5);
        ctx.shadowBlur = 6;
        ctx.strokeStyle = tok("text");
        ctx.lineWidth = 1.6;
        ctx.lineJoin = "round";
        ctx.beginPath();
        series.forEach((p, i) => (i === 0 ? ctx.moveTo(xOf(p[0]), yOf(p[1])) : ctx.lineTo(xOf(p[0]), yOf(p[1]))));
        ctx.stroke();
        ctx.restore();
      }

      // ---- trade bubbles (per second & side)
      const minUsd = opts.current.whaleUsd * 0.1;
      const agg = new Map<string, { sec: number; buy: boolean; usd: number; pv: number }>();
      const bubbleLabels: { x: number; y: number; text: string; buy: boolean }[] = [];
      for (const t of model.trades) {
        const sec = Math.floor(t[0] / 1000);
        if (sec < firstSec || sec > lastCol) continue;
        const key = `${sec}${t[3] ? "b" : "s"}`;
        const a = agg.get(key) ?? { sec, buy: t[3], usd: 0, pv: 0 };
        a.usd += t[4];
        a.pv += t[1] * t[4];
        agg.set(key, a);
      }
      const zoomK = Math.min(1.6, Math.max(0.6, Math.sqrt(colW / 2)));
      agg.forEach((a) => {
        if (a.usd < minUsd) return;
        const r = Math.max(2.5, Math.min(24, 6 * zoomK * Math.sqrt(a.usd / opts.current.whaleUsd)));
        const x = xOf(a.sec), y = yOf(a.pv / a.usd);
        if (y < -r || y > plotH + r) return;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = a.buy ? tokA("up", 0.35) : tokA("down", 0.35);
        ctx.fill();
        ctx.strokeStyle = a.buy ? tok("up") : tok("down");
        ctx.lineWidth = 1.2;
        ctx.stroke();
        if (a.usd >= opts.current.whaleUsd) bubbleLabels.push({ x, y: y - r - 4, text: `${a.buy ? "Bought" : "Sold"} ${usd(a.usd)}`, buy: a.buy });
      });
      ctx.font = "600 10.5px Inter Variable, system-ui";
      ctx.textAlign = "center";
      for (const b of bubbleLabels.slice(-12)) {
        const w = ctx.measureText(b.text).width + 10;
        const bx = Math.min(plotW - w / 2 - 2, Math.max(w / 2 + 2, b.x));
        const by = Math.max(14, b.y);
        ctx.fillStyle = tokA("bg", 0.78);
        roundRect(ctx, bx - w / 2, by - 11, w, 15, 5);
        ctx.fill();
        ctx.fillStyle = b.buy ? tok("up-hi") : tok("down-hi");
        ctx.fillText(b.text, bx, by);
      }
      ctx.textAlign = "left";

      // ---- live depth profile + labels on the biggest waiting orders (current book)
      const latest = v.panSec === 0 ? src[src.length - 1] : null;
      if (latest && nowSec - latest.sec <= 5) {
        const pb = new Float32Array(rows), pa = new Float32Array(rows);
        const pbq = new Float32Array(rows), paq = new Float32Array(rows);
        const fill = (flat: number[], g: Float32Array, gq: Float32Array) => {
          for (let i = 0; i < flat.length; i += 2) {
            const p = flat[i];
            if (p < lo || p >= hi) continue;
            const r = Math.floor((p - lo) / step);
            g[r] += p * flat[i + 1];
            gq[r] += flat[i + 1];
          }
        };
        fill(latest.bids, pb, pbq);
        fill(latest.asks, pa, paq);
        let pmax = 0;
        for (let r = 0; r < rows; r++) pmax = Math.max(pmax, pb[r], pa[r]);
        if (showProfile && pmax > 0) {
          const x0 = plotW;
          ctx.fillStyle = tokA("bg", 0.92);
          ctx.fillRect(x0, 0, profW, plotH);
          const rh = plotH / rows;
          for (let r = 0; r < rows; r++) {
            const val = Math.max(pb[r], pa[r]);
            if (val <= 0) continue;
            const w = Math.max(1, Math.sqrt(val / pmax) * (profW - 6));
            ctx.fillStyle = pb[r] >= pa[r] ? tokA("up", 0.75) : tokA("down", 0.75);
            ctx.fillRect(x0 + profW - 3 - w, plotH - (r + 1) * rh, w, Math.max(1, rh - 0.5));
          }
          ctx.fillStyle = tokA("text", 0.08);
          ctx.fillRect(x0, 0, 1, plotH);
          ctx.fillStyle = tok("text-3");
          ctx.font = "600 9px Inter Variable, system-ui";
          ctx.fillText("NOW", x0 + 6, plotH - 6);
        }
        // group rows into bands about 14px tall and label the 3 biggest on each side
        const bandRows = Math.max(1, Math.round(14 / (plotH / rows)));
        const bands: { y: number; usd: number; q: number; bid: boolean; p: number }[] = [];
        for (let r0 = 0; r0 < rows; r0 += bandRows) {
          let bu = 0, bq = 0, au = 0, aq = 0, bmax = 0, amax = 0, br = r0, ar = r0;
          for (let r = r0; r < Math.min(rows, r0 + bandRows); r++) {
            bu += pb[r]; bq += pbq[r]; au += pa[r]; aq += paq[r];
            if (pb[r] > bmax) { bmax = pb[r]; br = r; }
            if (pa[r] > amax) { amax = pa[r]; ar = r; }
          }
          const ry = (r: number) => plotH - ((r + 0.5) / rows) * plotH;
          if (bu > 0) bands.push({ y: ry(br), usd: bu, q: bq, bid: true, p: lo + (br + 0.5) * step });
          if (au > 0) bands.push({ y: ry(ar), usd: au, q: aq, bid: false, p: lo + (ar + 0.5) * step });
        }
        const pick = (bid: boolean) => bands.filter((b) => b.bid === bid).sort((a, b) => b.usd - a.usd).slice(0, 3);
        const chosen = [...pick(true), ...pick(false)].filter((b) => b.usd > 0).sort((a, b) => b.usd - a.usd);
        const placed: number[] = [];
        ctx.font = "600 11px Inter Variable, system-ui";
        for (const b of chosen) {
          if (b.y < 52 || b.y > plotH - 10 || placed.some((y) => Math.abs(y - b.y) < 20)) continue;
          placed.push(b.y);
          const text = `${b.bid ? "Buy" : "Sell"} ${usd(b.usd)}, ${fmtQty(b.q)} ${opts.current.base}`;
          const w = ctx.measureText(text).width + 16;
          const x = plotW - w - 6;
          ctx.strokeStyle = b.bid ? tokA("up", 0.55) : tokA("down", 0.55);
          ctx.setLineDash([2, 3]);
          ctx.beginPath(); ctx.moveTo(x - 30, Math.round(b.y) + 0.5); ctx.lineTo(x, Math.round(b.y) + 0.5); ctx.stroke();
          ctx.setLineDash([]);
          ctx.fillStyle = b.bid ? tokA("up-deep", 0.92) : tokA("down-deep", 0.92);
          roundRect(ctx, x, b.y - 10, w, 20, 7);
          ctx.fill();
          ctx.strokeStyle = b.bid ? tokA("up", 0.8) : tokA("down", 0.8);
          ctx.lineWidth = 1;
          ctx.stroke();
          ctx.fillStyle = b.bid ? tok("up-hi") : tok("down-hi");
          ctx.fillText(text, x + 8, b.y + 4);
        }
      }

      // ---- price axis
      const ax = plotW + profW;
      ctx.fillStyle = tokA("surface", 0.96);
      ctx.fillRect(ax, 0, AXIS_W, H);
      ctx.fillStyle = tokA("text", 0.08);
      ctx.fillRect(ax, 0, 1, H);
      ctx.font = "500 11px Inter Variable, system-ui";
      ctx.fillStyle = tok("text-3");
      for (let i = 0; i <= ticks; i++) {
        const p = hi - ((hi - lo) * i) / ticks;
        const y = (plotH * i) / ticks;
        ctx.fillText(fmtPrice(p), ax + 8, Math.min(plotH - 3, Math.max(11, y + 4)));
      }
      // ---- time axis
      ctx.fillStyle = tokA("surface", 0.96);
      ctx.fillRect(0, plotH, plotW + profW, TIME_H);
      ctx.fillStyle = tokA("text", 0.08);
      ctx.fillRect(0, plotH, plotW + profW, 1);
      ctx.fillStyle = tok("text-3");
      const tStep = cols <= 120 ? 15 : cols <= 300 ? 60 : cols <= 600 ? 120 : 180;
      for (let s = Math.ceil(firstSec / tStep) * tStep; s <= lastCol; s += tStep) {
        const x = xOf(s);
        const lbl = new Date(s * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: tStep < 60 ? "2-digit" : undefined });
        const w = ctx.measureText(lbl).width;
        if (x - w / 2 < 2 || x + w / 2 > plotW - 2) continue;
        ctx.fillRect(x, plotH, 1, 4);
        ctx.fillText(lbl, x - w / 2, plotH + 15);
      }

      // ---- last price tag
      const last = model.detail?.price ?? mid;
      const ly = yOf(last);
      if (ly > 0 && ly < plotH) {
        ctx.setLineDash([3, 4]);
        ctx.strokeStyle = tokA("text", 0.35);
        ctx.beginPath(); ctx.moveTo(0, Math.round(ly) + 0.5); ctx.lineTo(ax, Math.round(ly) + 0.5); ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = tok("text");
        roundRect(ctx, ax + 3, ly - 10, AXIS_W - 6, 20, 6);
        ctx.fill();
        ctx.fillStyle = tok("bg");
        ctx.font = "600 11px Inter Variable, system-ui";
        ctx.fillText(fmtPrice(last), ax + 9, ly + 4);
      }

      // ---- crosshair + tooltip
      const h = hover.current;
      const tipEl = tip.current;
      if (h && h.x < plotW && h.y < plotH && h.x >= 0 && h.y >= 0) {
        ctx.strokeStyle = tokA("text", 0.28);
        ctx.setLineDash([2, 3]);
        ctx.beginPath(); ctx.moveTo(0, Math.round(h.y) + 0.5); ctx.lineTo(plotW, Math.round(h.y) + 0.5); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(Math.round(h.x) + 0.5, 0); ctx.lineTo(Math.round(h.x) + 0.5, plotH); ctx.stroke();
        ctx.setLineDash([]);
        const p = hi - (h.y / plotH) * (hi - lo);
        ctx.fillStyle = tok("accent");
        roundRect(ctx, ax + 3, h.y - 10, AXIS_W - 6, 20, 6);
        ctx.fill();
        ctx.fillStyle = tok("text");
        ctx.font = "600 11px Inter Variable, system-ui";
        ctx.fillText(fmtPrice(p), ax + 9, h.y + 4);
        if (tipEl) {
          const c = Math.min(cols - 1, Math.max(0, Math.floor(h.x / colW)));
          const r = Math.min(rows - 1, Math.max(0, Math.floor(((plotH - h.y) / plotH) * rows)));
          const bv = bid[c * rows + r], av = ask[c * rows + r];
          const t = new Date((firstSec + c) * 1000).toLocaleTimeString();
          const base = String(opts.current.base || "").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch] || ch));
          const coins = (v: number) => `${p > 0 ? fmtQty(v / p) : "0"} ${base}`;
          const side = bv >= av
            ? (bv > 0 ? `<span style="color:${tok("up")}">Buy orders waiting: <b>${usd(bv)}</b> (${coins(bv)})</span>` : `<span style="color:${tok("text-3")}">No orders waiting here</span>`)
            : `<span style="color:${tok("down")}">Sell orders waiting: <b>${usd(av)}</b> (${coins(av)})</span>`;
          const distText = last > 0 ? `${((p - last) / last) * 100 >= 0 ? "+" : ""}${(((p - last) / last) * 100).toFixed(2)}% from price` : "";
          tipEl.innerHTML = `<b>${fmtPrice(p)}</b>${distText ? ` <span style="color:${tok("text-3")}">${distText}</span>` : ""}<br>${side}<br><span style="color:${tok("text-3")}">${t}</span>`;
          const tw = tipEl.offsetWidth, th = tipEl.offsetHeight;
          const tx = h.x + 16 + tw > plotW ? h.x - tw - 16 : h.x + 16;
          const ty = Math.min(plotH - th - 6, Math.max(6, h.y - th / 2));
          tipEl.style.transform = `translate(${tx}px, ${ty}px)`;
          tipEl.style.opacity = "1";
        }
      } else if (tipEl) {
        tipEl.style.opacity = "0";
      }
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [model]);

  return (
    <>
      <div ref={wrap} className={`heatwrap ${expanded ? "expanded" : ""}`}>
        <div className="heattools">
          <button className={`wide ${live ? "on" : ""}`} onClick={goLive} title="Follow the live price">Live</button>
          <button className="opt" onClick={() => zoomPrice(0.7)} title="Zoom in on price">+</button>
          <button className="opt" onClick={() => zoomPrice(1.4)} title="Zoom out on price">−</button>
          <span className="heatseg">
            {TIME_STEPS.map((t) => (
              <button key={t} className={viewSec === t ? "on" : ""} onClick={() => setTime(t)} title={`Show the last ${t / 60} minutes`}>{t / 60}m</button>
            ))}
          </span>
          <button className="opt" onClick={reset} title="Reset view" aria-label="Reset view"><Icon name="reset" size={15} /></button>
          <button onClick={() => setExpanded((x) => !x)} title={expanded ? "Close (Esc)" : "Full screen"} aria-label={expanded ? "Close full screen" : "Full screen"}><Icon name={expanded ? "close" : "expand"} size={15} /></button>
        </div>
        <canvas ref={ref} className="heatmap" />
        <div ref={tip} className="heattip" style={{ left: 0, top: 0, opacity: 0, transition: "opacity .15s" }} />
      </div>
      {expanded && <div className="heatbackdrop" onClick={() => setExpanded(false)} />}
      <div className="heatlegend">
        <span><i className="grad" style={{ background: cssGrad(BID_PAL) }} />Buy orders waiting</span>
        <span><i className="grad" style={{ background: cssGrad(ASK_PAL) }} />Sell orders waiting</span>
        <span><i className="dot" style={{ background: tokA("up", 0.4), boxShadow: `inset 0 0 0 1.5px ${tok("up")}` }} />Market buy</span>
        <span><i className="dot" style={{ background: tokA("down", 0.4), boxShadow: `inset 0 0 0 1.5px ${tok("down")}` }} />Market sell</span>
        <span className="muted">Brightest ≈ {scaleUsd ? usd(scaleUsd) : "—"} at one price</span>
        <span className="grow" />
        <span className="muted">Labels = biggest orders waiting right now</span>
        <span className="muted hint-desk">Scroll to zoom, Shift+scroll for time, drag to move, double-click to go live</span>
        <span className="muted hint-touch">Pinch to zoom, drag to move</span>
      </div>
    </>
  );
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}
