/**
 * Decorative 3D candlesticks (CSS 3D boxes: front, side and top faces, plus a wick). Only transform and opacity animate,
 * so the graphics card does the work. mode "scroll": on desktop the candles grow and the stage turns as the section
 * scrolls through the screen; "enter": they grow once when shown. Reduced motion and phones without scroll timelines:
 * a still picture. The shape is an illustration of a market, not data.
 */
const SERIES = (() => {
  // a rise with pullbacks, fixed so it looks the same for everyone
  const out: { o: number; c: number; h: number; l: number }[] = [];
  let p = 38;
  for (let i = 0; i < 16; i++) {
    const drift = i < 5 ? 4.2 : i < 8 ? -3.4 : i < 12 ? 5.6 : i === 13 ? -4.8 : 6.4;
    const o = p, c = Math.max(8, p + drift + Math.sin(i * 1.7) * 2.2);
    const h = Math.max(o, c) + 3 + Math.abs(Math.cos(i * 2.3)) * 5;
    const l = Math.min(o, c) - 3 - Math.abs(Math.sin(i * 1.1)) * 4;
    out.push({ o, c, h, l });
    p = c;
  }
  return out;
})();
const TOP = Math.max(...SERIES.map((x) => x.h));

export default function Candles3D({ mode = "enter", label = "Illustration of 3D candlesticks" }: { mode?: "scroll" | "enter"; label?: string }) {
  return (
    <div className={`c3d ${mode}`} role="img" aria-label={label}>
      <div className="c3d-stage">
        <div className="c3d-floor" aria-hidden="true" />
        {SERIES.map((k, i) => {
          const up = k.c >= k.o;
          const pct = (v: number) => `${(v / TOP) * 100}%`;
          return (
            <div key={i} className={`c3 ${up ? "up" : "down"}`} style={{ ["--i" as string]: i }}>
              <i className="wick" style={{ bottom: pct(k.l), height: pct(k.h - k.l) }} />
              <div className="body" style={{ bottom: pct(Math.min(k.o, k.c)), height: pct(Math.max(1.2, Math.abs(k.c - k.o))) }}>
                <b className="f" /><b className="s" /><b className="l" /><b className="t" />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
