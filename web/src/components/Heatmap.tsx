import { useEffect, useRef } from "react";
import type { FocusModel } from "../focusModel";
import { price as fmtPrice, usd } from "../format";

const COL_W = 3; // px per second
const ROW_H = 3; // px per price row

// dark -> blue -> cyan -> yellow -> white (resting liquidity intensity)
function palette(): Uint8ClampedArray {
  const stops = [
    [0, [11, 14, 20]],
    [0.25, [20, 50, 110]],
    [0.5, [0, 160, 200]],
    [0.75, [250, 210, 60]],
    [1, [255, 255, 255]],
  ] as const;
  const out = new Uint8ClampedArray(256 * 3);
  for (let i = 0; i < 256; i++) {
    const t = i / 255;
    let k = 0;
    while (k < stops.length - 2 && t > stops[k + 1][0]) k++;
    const [t0, c0] = stops[k];
    const [t1, c1] = stops[k + 1];
    const f = (t - t0) / (t1 - t0);
    for (let j = 0; j < 3; j++) out[i * 3 + j] = c0[j] + (c1[j] - c0[j]) * f;
  }
  return out;
}
const PAL = palette();

export default function Heatmap({ model, rangePct, whaleUsd, realOnly = true, persistSec = 10 }: {
  model: FocusModel; rangePct: number; whaleUsd: number; realOnly?: boolean; persistSec?: number;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const opts = useRef({ rangePct, whaleUsd, realOnly, persistSec });
  opts.current = { rangePct, whaleUsd, realOnly, persistSec };

  useEffect(() => {
    let raf = 0;
    let lastVersion = -1;
    let lastSize = "";
    const draw = () => {
      raf = requestAnimationFrame(draw);
      const cv = ref.current;
      if (!cv) return;
      const dpr = window.devicePixelRatio || 1;
      const W = cv.clientWidth, H = cv.clientHeight;
      const size = `${W}x${H}x${dpr}x${opts.current.rangePct}x${opts.current.realOnly}`;
      if (model.version === lastVersion && size === lastSize) return;
      lastVersion = model.version;
      lastSize = size;
      if (cv.width !== W * dpr || cv.height !== H * dpr) {
        cv.width = W * dpr;
        cv.height = H * dpr;
      }
      const ctx = cv.getContext("2d")!;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = "#0b0e14";
      ctx.fillRect(0, 0, W, H);

      const axisW = 76;
      const plotW = W - axisW;
      const cols = Math.max(10, Math.floor(plotW / COL_W));
      const rows = Math.max(10, Math.floor(H / ROW_H));
      const mid = model.mid();
      if (!mid || model.columns.length === 0) {
        ctx.fillStyle = "#7d8590";
        ctx.font = "13px system-ui";
        ctx.fillText(model.fullBook || model.columns.length ? "Building heatmap…" : "Syncing full order book from Binance…", 16, 24);
        return;
      }
      const half = (mid * opts.current.rangePct) / 100;
      const lo = mid - half, hi = mid + half;
      const step = (hi - lo) / rows;
      const nowSec = Math.floor(Date.now() / 1000);
      const firstSec = nowSec - cols + 1;
      const xOf = (sec: number) => (sec - firstSec) * COL_W;
      const yOf = (p: number) => H - ((p - lo) / step) * ROW_H;

      let refUsd = 0;
      // grid of USD resting size per (column, row)
      const grid = new Float32Array(cols * rows);
      let maxV = 0;
      const sorted = model.columns;
      let ci = 0;
      // fill each visible second with the latest snapshot at or before it (carry forward)
      let current = null as null | (typeof sorted)[number];
      for (let c = 0; c < cols; c++) {
        const sec = firstSec + c;
        while (ci < sorted.length && sorted[ci].sec <= sec) current = sorted[ci++];
        if (!current || sec - current.sec > 5) continue;
        const add = (flat: number[]) => {
          for (let i = 0; i < flat.length; i += 2) {
            const p = flat[i];
            if (p < lo || p >= hi) continue;
            const r = Math.floor((p - lo) / step);
            const idx = c * rows + r;
            grid[idx] += p * flat[i + 1];
            if (grid[idx] > maxV) maxV = grid[idx];
          }
        };
        add(current.bids);
        add(current.asks);
      }
      if (maxV > 0) {
        const img = ctx.createImageData(cols, rows);
        // scale to the 99th percentile so a single giant order doesn't wash out the rest
        const nz: number[] = [];
        for (let i = 0; i < grid.length; i++) if (grid[i] > 0) nz.push(grid[i]);
        nz.sort((a, b) => a - b);
        const ref = nz[Math.floor(nz.length * 0.99)] || maxV;
        refUsd = ref;
        if (opts.current.realOnly) {
          // "Real orders only": a big amount must sit at the same price for persistSec seconds.
          // Big orders that flash and vanish faster (likely fake) are shown as if they weren't there.
          const big = ref * 0.15;
          const need = opts.current.persistSec;
          for (let r = 0; r < rows; r++) {
            let start = -1;
            for (let c = 0; c <= cols; c++) {
              const isBig = c < cols && grid[c * rows + r] >= big;
              if (isBig && start < 0) start = c;
              if (!isBig && start >= 0) {
                // too short (or still unproven at the right edge) -> treat as not a real order
                if (c - start < need) {
                  for (let k = start; k < c; k++) grid[k * rows + r] = Math.min(grid[k * rows + r], big * 0.3);
                }
                start = -1;
              }
            }
          }
        }
        for (let c = 0; c < cols; c++) {
          for (let r = 0; r < rows; r++) {
            const v = grid[c * rows + r];
            const k = v > 0 ? Math.min(255, Math.floor(Math.sqrt(v / ref) * 255)) : 0;
            const o = ((rows - 1 - r) * cols + c) * 4;
            img.data[o] = PAL[k * 3];
            img.data[o + 1] = PAL[k * 3 + 1];
            img.data[o + 2] = PAL[k * 3 + 2];
            img.data[o + 3] = 255;
          }
        }
        const off = new OffscreenCanvas(cols, rows);
        off.getContext("2d")!.putImageData(img, 0, 0);
        ctx.imageSmoothingEnabled = false;
        ctx.drawImage(off, 0, 0, cols * COL_W, rows * ROW_H);
      }

      // price line (last trade price per second)
      const series = model.cvdSeries().filter((p) => p[0] >= firstSec && p[1] > 0);
      ctx.strokeStyle = "#e6edf3";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      series.forEach((p, i) => {
        const x = xOf(p[0]) + COL_W / 2, y = yOf(p[1]);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();

      // trade bubbles: aggregate per second & side
      const minUsd = opts.current.whaleUsd * 0.1;
      const agg = new Map<string, { sec: number; buy: boolean; usd: number; pv: number }>();
      for (const t of model.trades) {
        const sec = Math.floor(t[0] / 1000);
        if (sec < firstSec) continue;
        const key = `${sec}${t[3] ? "b" : "s"}`;
        const a = agg.get(key) ?? { sec, buy: t[3], usd: 0, pv: 0 };
        a.usd += t[4];
        a.pv += t[1] * t[4];
        agg.set(key, a);
      }
      agg.forEach((a) => {
        if (a.usd < minUsd) return;
        const r = Math.max(2.5, Math.min(22, 6 * Math.sqrt(a.usd / opts.current.whaleUsd)));
        const x = xOf(a.sec) + COL_W / 2, y = yOf(a.pv / a.usd);
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = a.buy ? "rgba(46,229,157,0.55)" : "rgba(255,84,112,0.55)";
        ctx.fill();
        ctx.strokeStyle = a.buy ? "#2ee59d" : "#ff5470";
        ctx.lineWidth = 1;
        ctx.stroke();
      });

      // price axis
      ctx.fillStyle = "#11151d";
      ctx.fillRect(plotW, 0, axisW, H);
      ctx.fillStyle = "#7d8590";
      ctx.font = "11px ui-monospace, monospace";
      for (let i = 0; i <= 8; i++) {
        const p = lo + ((hi - lo) * i) / 8;
        const y = yOf(p);
        ctx.fillText(fmtPrice(p), plotW + 6, Math.min(H - 4, Math.max(10, y + 4)));
        ctx.fillRect(plotW, y, 4, 1);
      }
      // colour legend
      if (refUsd > 0) {
        const lx = 10, ly = 10, lw = 130;
        ctx.fillStyle = "rgba(11,14,20,.8)";
        ctx.fillRect(lx - 6, ly - 4, lw + 12, 34);
        for (let i = 0; i < lw; i++) {
          const k = Math.floor((i / (lw - 1)) * 255);
          ctx.fillStyle = `rgb(${PAL[k * 3]},${PAL[k * 3 + 1]},${PAL[k * 3 + 2]})`;
          ctx.fillRect(lx + i, ly, 1, 8);
        }
        ctx.fillStyle = "#9aa4b2";
        ctx.font = "10px system-ui";
        ctx.fillText("small", lx, ly + 22);
        const t = `${usd(refUsd)}+ waiting`;
        ctx.fillText(t, lx + lw - ctx.measureText(t).width, ly + 22);
      }

      const last = model.detail?.price ?? mid;
      const ly = yOf(last);
      ctx.fillStyle = "#e6edf3";
      ctx.fillRect(plotW, ly - 8, axisW, 16);
      ctx.fillStyle = "#0b0e14";
      ctx.fillText(fmtPrice(last), plotW + 6, ly + 4);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [model]);

  return <canvas ref={ref} className="heatmap" />;
}
