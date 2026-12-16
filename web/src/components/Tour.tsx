import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";

const KEY = "fr.tourSeen";
const OPEN_EVENT = "fr-tour";

const STEPS: { title: string; text: string; icon: string; link?: [string, string] }[] = [
  { icon: "flow", title: "Green and red flow", text: "Green is money buying right now with market orders. Red is money selling. The bigger the gap, the more one-sided the market." },
  { icon: "coins", title: "Whales", text: "A whale is one single trade far bigger than normal for that coin. Each coin page shows its own whale size.", link: ["#/whales", "See whale trades"] },
  { icon: "wall", title: "The heatmap", text: "On a coin page, bright bands are orders waiting in the book. Price often stalls at a bright band and moves fast through dark areas." },
  { icon: "trophy", title: "The bots", text: "Bots trade pretend money on the live market, after fees. A bot is only ranked after 20 trades with a total above zero.", link: ["#/bot/arena", "Open the Bot Arena"] },
];

/** Opens the tour again (used by the Help page). */
export function showTour() {
  window.dispatchEvent(new Event(OPEN_EVENT));
}

function seen(): boolean {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return true; // no storage: never nag
  }
}

/** A short, skippable 4-step tour on the first visit. Keyboard: arrows move, Esc closes; focus stays inside. */
export default function Tour() {
  const [open, setOpen] = useState(false);
  const [i, setI] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const before = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const t = seen() ? 0 : window.setTimeout(() => setOpen(true), 1200);
    const again = () => { setI(0); setOpen(true); };
    window.addEventListener(OPEN_EVENT, again);
    return () => { window.clearTimeout(t); window.removeEventListener(OPEN_EVENT, again); };
  }, []);

  const close = () => {
    try { localStorage.setItem(KEY, "1"); } catch { /* ignore */ }
    setOpen(false);
    before.current?.focus?.();
  };

  useEffect(() => {
    if (!open) return;
    before.current = document.activeElement as HTMLElement | null;
    box.current?.querySelector<HTMLElement>("[data-autofocus]")?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); close(); }
      else if (e.key === "ArrowRight") setI((x) => Math.min(STEPS.length - 1, x + 1));
      else if (e.key === "ArrowLeft") setI((x) => Math.max(0, x - 1));
      else if (e.key === "Tab" && box.current) {
        const f = [...box.current.querySelectorAll<HTMLElement>("button, a[href]")];
        if (!f.length) return;
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!open) return null;
  const s = STEPS[i];
  const last = i === STEPS.length - 1;
  return (
    <div className="tourback" onClick={close}>
      <div className="tour card" role="dialog" aria-modal="true" aria-labelledby="tour-title" aria-describedby="tour-text" ref={box} onClick={(e) => e.stopPropagation()}>
        <div className="row between">
          <span className="small muted" aria-live="polite">Step {i + 1} of {STEPS.length}</span>
          <button className="toast-x" onClick={close} aria-label="Skip the tour">×</button>
        </div>
        <span className="tourico" aria-hidden><Icon name={s.icon} size={22} /></span>
        <h2 id="tour-title">{s.title}</h2>
        <p id="tour-text">{s.text}</p>
        {s.link && <a className="small" href={s.link[0]} onClick={close}>{s.link[1]}</a>}
        <div className="tourdots" aria-hidden>{STEPS.map((_, k) => <i key={k} className={k === i ? "on" : ""} />)}</div>
        <div className="row between tourbtns">
          <button onClick={close}>Skip</button>
          <span className="row" style={{ gap: 8 }}>
            {i > 0 && <button onClick={() => setI(i - 1)}>Back</button>}
            <button className="primary" data-autofocus onClick={() => (last ? close() : setI(i + 1))}>{last ? "Done" : "Next"}</button>
          </span>
        </div>
      </div>
    </div>
  );
}
