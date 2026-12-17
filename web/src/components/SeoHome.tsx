import { useEffect, useRef } from "react";
import { seoHomeNode } from "../seoHome";

/** Shows the home page's about text (from index.html) below the scanner. */
export default function SeoHome() {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // below the scanner, so it can wait until the browser is idle (keeps start-up fast)
    const put = () => {
      const n = seoHomeNode();
      const el = box.current;
      if (n && el && !el.contains(n)) el.appendChild(n);
    };
    if (typeof window.requestIdleCallback === "function") {
      const id = window.requestIdleCallback(put, { timeout: 3000 });
      return () => window.cancelIdleCallback(id);
    }
    const t = window.setTimeout(put, 600);
    return () => window.clearTimeout(t);
  }, []);
  return <section ref={box} className="page seo-wrap" aria-label="About FlowRadar" />;
}
