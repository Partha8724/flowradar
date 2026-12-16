import { useEffect, useRef } from "react";
import type { FocusModel } from "../focusModel";
import { usd } from "../format";
import { tok } from "../theme";

/** Price (top) and cumulative volume delta (bottom) for the last 15 minutes. */
export default function CvdChart({ model }: { model: FocusModel }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    let raf = 0, lastV = -1, lastW = 0;
    const draw = () => {
      raf = requestAnimationFrame(draw);
      const cv = ref.current;
      if (!cv) return;
      const dpr = window.devicePixelRatio || 1;
      const W = cv.clientWidth, H = cv.clientHeight;
      if (model.version === lastV && W === lastW) return;
      lastV = model.version;
      lastW = W;
      cv.width = W * dpr;
      cv.height = H * dpr;
      const ctx = cv.getContext("2d")!;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);
      const s = model.cvdSeries().filter((p) => p[1] > 0).slice(-900);
      if (s.length < 2) {
        ctx.fillStyle = tok("text-3");
        ctx.font = "12px system-ui";
        ctx.fillText("Collecting trades…", 10, 20);
        return;
      }
      const t0 = s[0][0], t1 = s[s.length - 1][0];
      const x = (t: number) => ((t - t0) / Math.max(1, t1 - t0)) * (W - 70);
      const half = H / 2;
      const line = (vals: number[], top: number, h: number, color: string, fill: boolean) => {
        const mn = Math.min(...vals), mx = Math.max(...vals);
        const y = (v: number) => top + h - 6 - ((v - mn) / (mx - mn || 1)) * (h - 12);
        ctx.beginPath();
        vals.forEach((v, i) => (i ? ctx.lineTo(x(s[i][0]), y(v)) : ctx.moveTo(x(s[i][0]), y(v))));
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.5;
        ctx.stroke();
        if (fill) {
          ctx.lineTo(x(t1), top + h - 6);
          ctx.lineTo(x(t0), top + h - 6);
          ctx.closePath();
          ctx.fillStyle = color + "22";
          ctx.fill();
        }
        return { mn, mx };
      };
      line(s.map((p) => p[1]), 0, half, tok("text"), false);
      const cvdVals = s.map((p) => p[2] - s[0][2]);
      const net = cvdVals[cvdVals.length - 1];
      line(cvdVals, half, half, net >= 0 ? tok("up") : tok("down"), true);
      ctx.fillStyle = tok("text-3");
      ctx.font = "11px system-ui";
      ctx.fillText("Price", W - 64, 14);
      ctx.fillText("Net delta", W - 64, half + 14);
      ctx.fillStyle = net >= 0 ? tok("up") : tok("down");
      ctx.font = "12px ui-monospace, monospace";
      ctx.fillText(usd(net, true), W - 64, half + 30);
      ctx.fillStyle = tok("hair-2");
      ctx.fillRect(0, half, W, 1);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [model]);
  return <canvas ref={ref} className="cvd" />;
}
