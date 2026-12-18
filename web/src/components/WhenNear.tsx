import { useEffect, useRef, useState } from "react";

/** Renders its children only once the spot comes near the screen (keeps the first load of a long page light). */
export default function WhenNear({ children, minHeight = 600, margin = "800px" }: { children: React.ReactNode; minHeight?: number; margin?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);
  useEffect(() => {
    const el = box.current;
    if (!el || near) return;
    if (typeof IntersectionObserver === "undefined") { setNear(true); return; }
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { setNear(true); io.disconnect(); } }, { rootMargin: margin });
    io.observe(el);
    return () => io.disconnect();
  }, [near, margin]);
  return <div ref={box} style={near ? undefined : { minHeight }}>{near ? children : null}</div>;
}
