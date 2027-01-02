import { useEffect, useRef, useState } from "react";
import { appVersion, haptic, inApp, onBack } from "../native";
import { useBilling } from "./Billing";

/**
 * Phones and the Android app: a five-tab bar (Markets, Today, Signals, Learn, More), like the big phone apps,
 * and a "More" sheet that reaches every other page of the website. Desktop keeps the top menu.
 */

type Tab = "scanner" | "today" | "signals" | "learn" | "more";

const svg = (d: JSX.Element) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d}</svg>
);

const TAB_ICONS: Record<Tab, JSX.Element> = {
  scanner: svg(<path d="M4 18V10M9 18V6M14 18v-5M19 18V8" />),
  today: svg(<><path d="M12 3v2M12 19v2M5 12H3M21 12h-2M6.3 6.3 4.9 4.9M19.1 19.1l-1.4-1.4M6.3 17.7l-1.4 1.4M19.1 4.9l-1.4 1.4" /><circle cx="12" cy="12" r="4" /></>),
  signals: svg(<path d="M3 12h3l3-7 4 14 3-7h5" />),
  learn: svg(<><path d="M3 8.5 12 4l9 4.5-9 4.5-9-4.5Z" /><path d="M7 10.5V15c0 1.4 2.2 3 5 3s5-1.6 5-3v-4.5M21 8.5V14" /></>),
  more: svg(<><rect x="4" y="4" width="6.5" height="6.5" rx="1.8" /><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.8" /><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.8" /><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.8" /></>),
};

const TABS: [Tab, string, string][] = [
  ["scanner", "#/", "Markets"],
  ["today", "#/today", "Today"],
  ["signals", "#/signals", "Signals"],
  ["learn", "#/learn", "Learn"],
];

const ROW_ICONS: Record<string, JSX.Element> = {
  study: svg(<path d="M4 4v16h16M7 15l4-5 4 2 5-7" />),
  radar: svg(<><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="M12 12l6-6"/></>),
  whales: svg(<><path d="M3 13c2-4 6-6 10-6 4 0 7 2 8 5-2 3-5 5-9 5-3 0-5-1-6-2l-3 2 1-4Z" /><circle cx="16" cy="11" r=".8" fill="currentColor" /></>),
  forex: svg(<path d="M3 17h18l-3-6H6l-3 6ZM7 11l2-4h6l2 4" />),
  bot: svg(<><rect x="4" y="8" width="16" height="11" rx="3" /><path d="M12 4v4M9 13h.01M15 13h.01M9.5 16h5" /></>),
  strategies: svg(<path d="m3 17 6-6 4 4 8-8M15 7h6v6" />),
  practice: svg(<><circle cx="12" cy="12" r="9"/><path d="M10 8v8l6-4z"/></>),
  charts: svg(<><rect x="3.5" y="4" width="7.5" height="7" rx="1.5" /><rect x="13" y="4" width="7.5" height="7" rx="1.5" /><rect x="3.5" y="13" width="7.5" height="7" rx="1.5" /><rect x="13" y="13" width="7.5" height="7" rx="1.5" /></>),
  liquidations: svg(<><path d="M12 3c3 4 6 7 6 11a6 6 0 0 1-12 0c0-4 3-7 6-11Z" /><path d="M9.5 15.5h5" /></>),
  zones: svg(<><rect x="4" y="5" width="16" height="4.5" rx="1" /><rect x="4" y="14.5" width="16" height="4.5" rx="1" /><path d="m4 12.5 5-1.5 4 2 7-2.5" /></>),
  truth: svg(<><circle cx="11" cy="11" r="7" /><path d="m16.2 16.2 4.3 4.3M8 11.2l2.2 2.2L14.2 9" /></>),
  alerts: svg(<><path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15L6 16Z" /><path d="M10 20.5a2 2 0 0 0 4 0" /></>),
  trade: svg(<path d="M7 7h12l-3-3M17 17H5l3 3" />),
  record: svg(<><rect x="5" y="3" width="14" height="18" rx="2" /><path d="M9 8h6M9 12h6M9 16h3" /></>),
  account: svg(<><circle cx="12" cy="8" r="4" /><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6" /></>),
  plans: svg(<><path d="M12 3 4 7v6c0 4 3.4 7 8 8 4.6-1 8-4 8-8V7l-8-4Z" /><path d="m9 12 2 2 4-4" /></>),
  help: svg(<><circle cx="12" cy="12" r="9" /><path d="M9.6 9.3a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2.2-2.4 3.6M12 17h.01" /></>),
  app: svg(<><rect x="7" y="2.5" width="10" height="19" rx="2.5" /><path d="M11 18.5h2" /></>),
  legal: svg(<path d="M6 3h9l4 4v14H6V3ZM14 3v5h5M9 12h7M9 16h7" />),
};

interface Row { key: string; href: string; label: string; note?: string }

/** The pages that live under "More": the tab lights up while you are on one of them. */
export const MORE_ROUTES = ["study", "radar", "zones", "truth", "whales", "charts", "practice", "liquidations", "alerts", "metals", "forex", "bot", "strategies", "account", "pricing", "help", "support", "app", "terms", "privacy", "refunds", "me", "signin", "signup", "forgot"];

/** Which tab is lit for a route (the first part of the hash, e.g. "whales"). Coin pages light none. */
export function tabFor(route: string): Tab | null {
  if (route === "" || route === "scanner") return "scanner";
  if (route === "today" || route === "signals" || route === "learn") return route;
  if (MORE_ROUTES.some((r) => route === r || route.startsWith(`${r}?`))) return "more";
  return null;
}

export default function MobileNav({ route }: { route: string }) {
  const [open, setOpen] = useState(false);
  const billing = useBilling();
  const lit = open ? "more" : tabFor(route);

  useEffect(() => {
    const close = () => setOpen(false);
    window.addEventListener("hashchange", close);
    return () => window.removeEventListener("hashchange", close);
  }, []);

  const tap = (k: Tab) => () => {
    haptic("info");
    if (k === "more") setOpen((o) => !o);
    else setOpen(false);
  };

  return (
    <>
      <nav className="tabbar" aria-label="Main">
        {TABS.map(([k, href, label]) => (
          <a key={k} href={href} className={lit === k ? "on" : ""} aria-current={lit === k ? "page" : undefined} onClick={tap(k)}>
            <i>{TAB_ICONS[k]}</i>
            <span>{label}</span>
          </a>
        ))}
        <button type="button" className={lit === "more" ? "on" : ""} aria-expanded={open} aria-haspopup="dialog" onClick={tap("more")}>
          <i>{TAB_ICONS.more}</i>
          <span>More</span>
        </button>
      </nav>
      {open && <MoreSheet onClose={() => setOpen(false)} route={route} accounts={!!billing?.accounts} user={billing?.user?.email ?? null} pricing={!!billing?.enabled} />}
    </>
  );
}

function MoreSheet({ onClose, route, accounts, user, pricing }: { onClose: () => void; route: string; accounts: boolean; user: string | null; pricing: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const [version, setVersion] = useState<string | null>(null);
  const app = inApp();

  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    box.current?.querySelector<HTMLElement>("a, button")?.focus({ preventScroll: true });
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    const offBack = onBack(onClose);
    if (app) appVersion().then(setVersion);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
      offBack();
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const groups: [string, Row[]][] = [
    ["Markets", [
      { key: "study", href: "#/study", label: "Market study", note: "Test rules and practise with simulated funds" },
      { key: "radar", href: "#/radar", label: "Market radar", note: "Momentum, replay and journal" },
      { key: "zones", href: "#/zones", label: "Live Zones", note: "Live buys and sells in every zone and order block" },
      { key: "truth", href: "#/truth", label: "Truth Check", note: "Paste a trading tip, see if it is a trick" },
      { key: "whales", href: "#/whales", label: "Whales & big orders", note: "Big trades and big orders, live" },
      { key: "forex", href: "#/forex", label: "Forex & gold", note: "Gold, silver and currency pairs" },
      { key: "practice", href: "#/practice", label: "Practice", note: "Replay, test rules and paper trade" },
      { key: "charts", href: "#/charts", label: "Charts", note: "Up to 4 coins on one screen" },
      { key: "liquidations", href: "#/liquidations", label: "Liquidation map", note: "Where longs and shorts could be force-closed" },
      { key: "alerts", href: "#/alerts", label: "Alerts", note: "Price, whales, liquidations, order flow" },
    ]],
    ["Trade & bots", [
      { key: "bot", href: "#/bot", label: "AI bots", note: "Bots tested in public with pretend money" },
      { key: "strategies", href: "#/strategies", label: "Strategies", note: "Every strategy tested on every coin" },
      { key: "trade", href: "#/account", label: "Trade", note: "Your Binance demo account" },
      { key: "record", href: "#/signals/record", label: "Signal record", note: "Every past signal and how it did" },
    ]],
    ["Your account", [
      ...(accounts ? [{ key: "account", href: user ? "#/me" : "#/signin", label: user ? "Your account" : "Sign in", note: user ?? "Same account on the app and the website" }] : []),
      ...(pricing ? [{ key: "plans", href: "#/pricing", label: "Plans & free trial", note: "Free, Lite and Pro" }] : []),
      { key: "help", href: "#/help", label: "Help, 24/7", note: "A real person answers, any hour" },
      { key: "app", href: "#/app", label: app ? "App updates" : "Android app", note: app ? (version ? `You have version ${version}` : "See what's new") : "Download FlowRadar for Android" },
    ]],
    ["About", [
      { key: "legal", href: "#/terms", label: "Terms, payments & privacy" },
    ]],
  ];
  const here = (href: string) => (href === "#/me" ? ["me", "signin"].includes(route) : href.replace(/^#\//, "").split("/")[0] === route.split("?")[0]);

  return (
    <div className="sheetwrap" onClick={onClose}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label="More" ref={box} onClick={(e) => e.stopPropagation()}>
        <div className="sheetgrab" aria-hidden="true" />
        <div className="sheethead">
          <h2>More</h2>
          <button type="button" className="sheetx" onClick={onClose} aria-label="Close">
            {svg(<path d="M6 6l12 12M18 6 6 18" />)}
          </button>
        </div>
        {groups.map(([title, rows]) => (
          <section key={title} className="sheetgroup" aria-label={title}>
            <h3>{title}</h3>
            <ul>
              {rows.map((r) => (
                <li key={r.key}>
                  <a href={r.href} className={here(r.href) ? "on" : ""} onClick={() => { haptic("info"); onClose(); }}>
                    <i className={`sheetic ic-${r.key}`}>{ROW_ICONS[r.key]}</i>
                    <span className="sheettext"><b>{r.label}</b>{r.note && <small>{r.note}</small>}</span>
                    <svg className="chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m9 6 6 6-6 6" /></svg>
                  </a>
                </li>
              ))}
            </ul>
          </section>
        ))}
        <p className="sheetfoot">FlowRadar{app && version ? ` for Android ${version}` : ""} · web {__BUILD__}. Not financial advice.</p>
      </div>
    </div>
  );
}
