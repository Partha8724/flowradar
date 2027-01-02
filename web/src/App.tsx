import { Suspense, lazy, useEffect, useState } from "react";
import { startFollowing } from "./topTraders";
import { onTraderMove } from "./alerts";
import { setAlertPlan, startAlertEngine } from "./alertRules";
import { startTelegramSync } from "./telegram";
import { useLive } from "./store";
import ErrorBoundary from "./components/ErrorBoundary";
import { RadarMark } from "./components/Brand";
import Scanner from "./pages/Scanner";
import Login from "./pages/Login";

// heavy pages load only when opened -> first screen appears faster
const Research = lazy(() => import("./pages/Research"));
const Radar = lazy(() => import("./pages/Radar"));
const Coin = lazy(() => import("./pages/Coin"));
const Memes = lazy(() => import("./pages/Memes"));
const Whales = lazy(() => import("./pages/Whales"));
const Metals = lazy(() => import("./pages/Metals"));
const SignIn = lazy(() => import("./pages/SignIn"));
const Today = lazy(() => import("./pages/Today"));
const Account = lazy(() => import("./pages/Account"));
const BotPage = lazy(() => import("./pages/Bot"));
const Terms = lazy(() => import("./pages/Terms"));
const Support = lazy(() => import("./pages/Support"));
const Strategies = lazy(() => import("./pages/Strategies"));
const Learn = lazy(() => import("./pages/Learn"));
const Zones = lazy(() => import("./pages/Zones"));
const Truth = lazy(() => import("./pages/Truth"));
const StrategyBots = lazy(() => import("./pages/StrategyBots"));
const Signals = lazy(() => import("./pages/Signals"));
const SignalRecord = lazy(() => import("./pages/Record"));
const Alerts = lazy(() => import("./pages/Alerts"));
const LiqMap = lazy(() => import("./pages/LiqMap"));
const Practice = lazy(() => import("./pages/Practice"));
const Charts = lazy(() => import("./pages/Charts"));
import AppBanner from "./components/AppBanner";
import AppUpdate from "./components/AppUpdate";
import MobileNav from "./components/MobileNav";
import { inApp } from "./native";
import SeoHome from "./components/SeoHome";
import WhenNear from "./components/WhenNear";
const Story = lazy(() => import("./components/Story"));
const AppDownload = lazy(() => import("./pages/AppDownload"));
const PrivacyPage = lazy(() => import("./pages/Legal").then((m) => ({ default: m.PrivacyPage })));
const RefundsPage = lazy(() => import("./pages/Legal").then((m) => ({ default: m.RefundsPage })));

// once the first screen is up, quietly download the other pages so every tab opens instantly
if (typeof window !== "undefined") {
  const warm = () => {
    for (const load of [() => import("./pages/Coin"), () => import("./pages/Today"), () => import("./pages/Whales"),
      () => import("./pages/Bot"), () => import("./pages/Metals"), () => import("./pages/Account")]) load().catch(() => undefined);
  };
  const ric = (window as unknown as { requestIdleCallback?: (f: () => void, o?: object) => void }).requestIdleCallback;
  // a few seconds after load, when the browser is idle, so it never competes with the first screen
  window.addEventListener("load", () => setTimeout(() => (ric ? ric(warm, { timeout: 4000 }) : warm()), 6000), { once: true });
}

function PageSkeleton() {
  return (
    <div className="page">
      <div className="skel" style={{ width: 240, height: 34, marginBottom: 20 }} />
      <div className="stats">
        {[0, 1, 2, 3].map((i) => <div key={i} className="skel" style={{ height: 96, borderRadius: 20 }} />)}
      </div>
      <div className="skel" style={{ height: 420, borderRadius: 20 }} />
    </div>
  );
}

const NAV: [string, string, string][] = [
  ["today", "#/today", "Today"],
  ["scanner", "#/", "Scanner"],
  ["signals", "#/signals", "Signals"],
  ["whales", "#/whales", "Whales"],
  ["metals", "#/forex", "Forex"],
  ["bot", "#/bot", "AI Bot"],
  ["account", "#/account", "Trade"],
];
import { apiUrl, live } from "./store";
import { getToken } from "./api";
import { AlertBell, Toasts } from "./components/AlertCenter";
import { AdminPage, PlanBadge, PricingPage, useAccess, useBilling } from "./components/Billing";
import type { Market } from "./types";
import { SUPPORT_EMAIL, telegramUrl } from "./contact";
import { Icon } from "./components/Icon";
import Tour from "./components/Tour";

function useHash(): string {
  const [h, setH] = useState(location.hash || "#/");
  useEffect(() => {
    const on = () => {
      setH(location.hash || "#/");
      window.scrollTo({ top: 0 });
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return h;
}

/** The one place that shows the connection: Live (socket), Live with 2 s updates (backup polling), Connecting, Reconnecting. */
export function statusLabel(status: string, via: string, everLive: boolean): [string, string, string] {
  if (status === "live") {
    return via === "backup"
      ? ["Live", "2s updates", "Live data by the backup connection (your network blocks live sockets), updated every 2 seconds"]
      : ["Live", "", "Live data, pushed as it happens"];
  }
  return everLive ? ["Reconnecting", "", "No data is arriving right now - reconnecting"] : ["Connecting", "", "Connecting to the FlowRadar server"];
}

function StatusDot() {
  const status = useLive((s) => s.status);
  const via = useLive((s) => s.via);
  const everLive = useLive((s) => s.everLive);
  const [label, note, tip] = statusLabel(status, via, everLive);
  const cls = status === "live" ? "live" : everLive ? "reconnecting" : "connecting";
  return (
    <span className={`status status-${cls}`} role="status" aria-live="polite" title={tip}>
      {label}{note && <small>, {note}</small>}
    </span>
  );
}

/** Shown when the connection has been down for a while, so nobody stares at an empty page. */
function OfflineBanner() {
  const status = useLive((s) => s.status);
  const waking = useLive((s) => s.waking);
  const [long, setLong] = useState(false);
  useEffect(() => {
    if (status === "live") {
      setLong(false);
      return;
    }
    const t = window.setTimeout(() => setLong(true), 15000);
    return () => window.clearTimeout(t);
  }, [status]);
  if (waking && status !== "live") {
    return <div className="softbanner" role="status"><span>Waking up the server… a free server sleeps when nobody visits and takes up to a minute to start.</span></div>;
  }
  if (!long || status === "live") return null;
  return (
    <div className="softbanner">
      <span>Live data is offline right now. FlowRadar keeps retrying by itself (a sleeping free server can take up to a minute to wake up).</span>
      <button className="small" onClick={() => live.reconnect()}>Retry now</button>
    </div>
  );
}

function ProblemBanner() {
  const problem = useLive((s) => s.problem);
  const soft = useLive((s) => s.problemSoft);
  const [hidden, setHidden] = useState<string | null>(null);
  if (!problem || hidden === problem) return null;
  if (soft) {
    return (
      <div className="softbanner">
        <span>{problem}</span>
        <button className="toast-x" onClick={() => setHidden(problem)} title="Hide">×</button>
      </div>
    );
  }
  return (
    <div className="problembanner">
      <b>Binance connection problem.</b> {problem}
      <div className="small">It retries every 30 seconds. Check <a href="/api/health" target="_blank" rel="noreferrer">/api/health</a> for details.</div>
    </div>
  );
}

/** "Sign in" for visitors, their email for signed-in customers (only when accounts are switched on). */
function UserButton() {
  const billing = useBilling();
  if (!billing?.accounts) return null;
  const u = billing.user;
  return <a className="small linkbtn" href={u ? "#/me" : "#/signin"}>{u ? u.email.split("@")[0] : "Sign in"}</a>;
}

function LogoutButton() {
  const [has, setHas] = useState(!!getToken());
  useEffect(() => {
    const on = () => setHas(!!getToken());
    window.addEventListener("fr-login", on);
    window.addEventListener("fr-logout", on);
    return () => {
      window.removeEventListener("fr-login", on);
      window.removeEventListener("fr-logout", on);
    };
  }, []);
  void apiUrl;
  if (!has) return null;
  return <button className="small" onClick={() => live.logout()} title="Log out">Log out</button>;
}

const TITLES: Record<string, string> = {
  study: "Market study and rule builder",
  radar: "Market radar, replay and journal",
  "": "Live Crypto Order Flow and Whale Alerts", scanner: "Live order flow scanner", today: "Today's money flow", memes: "Meme Tokens", whales: "Whales & big orders",
  metals: "Forex & gold", forex: "Forex & gold", bot: "AI trading bots", account: "Trade", pricing: "Pricing", terms: "Terms, payments & privacy", help: "Help, 24/7", support: "Help, 24/7", privacy: "Privacy", refunds: "Refunds", app: "Android app", signin: "Sign in", signup: "Create account", forgot: "Reset password", me: "Your account", signals: "Signals", strategies: "Strategies on every coin", learn: "Chart school: candle patterns, support, resistance and liquidity",
  admin: "Owner", owner: "Owner",
  zones: "Live Zones: real buys and sells in every zone",
  truth: "Truth Check: is this trading tip good or a trick?",
  alerts: "Price, whale and liquidation alerts", liquidations: "Liquidation map", practice: "Practice · Replay and paper trading", charts: "Charts: several coins on one screen",
};

const DESCRIPTIONS: Record<string, string> = {
  "": "Live crypto order flow for every Binance coin: buy and sell pressure, whale alerts, order book heatmaps and bots tested in public. BTC and ETH free.",
  today: "Today's crypto money flow: the coins with the most buying, selling, volume and price change since the daily open.",
  memes: "Solana spot pools, recent swaps and market cap levels on Pump.fun and PumpSwap.",
  whales: "Live whale trades and big orders on Binance: large trades, orders placed and pulled, and big-trader longs and shorts.",
  forex: "Live gold, silver and EUR/USD prices next to real exchange order flow for gold, plus every pair from your MT5 broker.",
  metals: "Live gold, silver and EUR/USD prices next to real exchange order flow for gold, plus every pair from your MT5 broker.",
  bot: "AI trading bots tested on the live market with paper money: win rate, accuracy and profit after fees, updated live.",
  account: "Trade with your own Binance demo account from FlowRadar.",
  pricing: "FlowRadar plans: Free, Lite and Pro, paid in USDT, with a free trial.",
  terms: "FlowRadar terms, payments, refunds and privacy policy.",
  privacy: "What FlowRadar keeps about you, and why.",
  signals: "Crypto trade signal setups, why they are paused after an 18-month test, and the public record of every signal shown.",
  strategies: "Ten rule-based crypto strategies on every coin: live status, backtests since 2017, equity curves and trade lists.",
  app: "Download the FlowRadar Android app, with its version, size and SHA-256 checksum.",
  refunds: "When FlowRadar refunds a payment, and how to ask.",
  help: "FlowRadar customer support: a real person answers 24/7 by email and Telegram.",
  support: "FlowRadar customer support: a real person answers 24/7 by email and Telegram.",
  coin: "Live order flow, order-book heatmap, big orders and trades for this coin.",
  zones: "A big live crypto chart with the real buys and sells inside every support, resistance, demand zone, supply zone, order block and gap.",
  truth: "Paste any crypto trading tip and see if it won, how often luck alone wins the same trade, and if the leverage is too dangerous.",
  alerts: "Crypto alerts for price levels, fast moves, whale trades, liquidations and heavy buying or selling. One alert free on BTC and ETH.",
  liquidations: "Liquidation heatmap: estimated levels where leveraged longs and shorts would be force-closed, with real liquidations from Binance and OKX.",
  practice: "Replay candles, test rules and practice with simulated funds on live markets.",
  charts: "Up to four live crypto charts on one screen, each with its own coin, market and timeframe.",
};

/** Company-style footer: what FlowRadar is, every page, trust facts, live system status. */
function SiteFooter() {
  const fb = useBilling();
  const contact = fb?.contact || SUPPORT_EMAIL;
  const tg = fb?.telegram?.replace(/^@/, "") || "";
  return (
    <footer className="sitefoot">
      <div className="footgrid">
        <div className="footbrand">
          <a className="brand" href="#/"><RadarMark size={28} spin={false} /><span>FlowRadar</span></a>
          <p>Live crypto order flow. See where the money moves - every trade, every second.</p>
        </div>
        <nav aria-label="Product">
          <h3>Product</h3>
          <a href="#/">Scanner</a><a href="#/radar">Market radar</a><a href="#/study">Study</a><a href="#/signals">Signals</a><a href="#/today">Today</a><a href="#/whales">Whales</a><a href="#/memes">Meme Tokens</a><a href="#/zones">Live Zones</a><a href="#/charts">Charts</a><a href="#/liquidations">Liquidation map</a><a href="#/alerts">Alerts</a><a href="#/forex">Forex &amp; gold</a><a href="#/bot/arena">AI bots</a><a href="#/strategies">Strategies</a><a href="#/learn">Chart school</a><a href="#/truth">Truth Check</a><a href="#/account">Trade</a>
        </nav>
        <nav aria-label="Plans">
          <h3>Plans</h3>
          <a href="/pricing">Pricing</a><a href="#/pricing">Free trial</a>
          <a href="#/app">Android app</a>
        </nav>
        <nav aria-label="Trust">
          <h3>Trust</h3>
          <a href="/about">About</a><a href="/terms">Terms</a><a href="/privacy">Privacy</a><a href="#/refunds">Refunds</a>
          <a href="https://github.com/Partha8724/flowradar" target="_blank" rel="noreferrer">Open source code</a>
        </nav>
        <nav aria-label="Learn">
          <h3>Learn</h3>
          <a href="/crypto-order-flow">Crypto order flow</a><a href="/whale-alerts">Whale alerts</a><a href="/order-book-heatmap">Order book heatmap</a>
          <a href="/bitcoin-buy-sell-pressure">BTC buy and sell pressure</a><a href="/ai-trading-bots">AI trading bots</a><a href="/gold-order-flow">Gold order flow</a>
          <a href="/learn">Guides</a><a href="/whales">Latest whale trades</a>
        </nav>
        <nav aria-label="Contact">
          <h3>Help, 24/7</h3>
          <a href="#/help">Help center</a>
          <a href={`mailto:${contact}`}>{contact}</a>
          {tg && <a href={telegramUrl(tg)} target="_blank" rel="noreferrer">Telegram @{tg}</a>}
          <span className="footnote">A real person answers, any hour</span>
        </nav>
      </div>
      <div className="footlegal">
        <span>Data from Binance public market feeds and your MT5 broker. Order flow shows what traders did, not what they will do - not financial advice.</span>
        <span>Charts by <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">TradingView</a></span>
        <span>Version {__BUILD__}</span>
      </div>
    </footer>
  );
}

function NotFound() {
  return (
    <div className="page">
      <div className="empty" style={{ maxWidth: 520, margin: "40px auto" }}>
        <h2 style={{ marginBottom: 8 }}>Page not found</h2>
        <p className="muted">This address doesn't exist on FlowRadar.</p>
        <p className="row" style={{ justifyContent: "center", gap: 18 }}><a href="#/">Go to the scanner</a><a href="#/today">Today</a><a href="#/bot/arena">AI bots</a></p>
      </div>
    </div>
  );
}

export default function App() {
  const hash = useHash();
  useEffect(() => startFollowing(onTraderMove), []); // alerts for followed top traders, on every page
  useEffect(() => startAlertEngine(), []); // the visitor's own alert rules, checked on every page
  useEffect(() => startTelegramSync(), []); // the same rules on the server, when Telegram is connected
  const billing = useBilling();
  const access = useAccess();
  useEffect(() => {
    const tier = billing && !billing.enabled ? "owner" : access?.tier ?? "free";
    setAlertPlan(tier, billing?.free_coins, tier !== "free");
  }, [billing, access]);
  const auth = useLive((s) => s.auth);
  const parts = hash.replace(/^#\/?/, "").split("/");
  let page: JSX.Element;
  let active = "scanner";
  if (parts[0] === "coin" && parts[1] && parts[2]) {
    page = <Coin key={hash} market={parts[1] as Market} symbol={parts[2].toUpperCase()} />;
    active = "";
  } else if (parts[0] === "study") {
    page = <Research key={hash} initial={parts[1]} />;
    active = "study";
  } else if (parts[0] === "radar") {
    page = <Radar />;
    active = "radar";
  } else if (parts[0] === "pricing") {
    page = <PricingPage />;
    active = "";
  } else if (parts[0] === "admin" || parts[0] === "owner") {
    page = <AdminPage />;
    active = "";
  } else if (parts[0] === "terms") {
    page = <Terms />;
    active = "";
  } else if (parts[0] === "signals") {
    page = parts[1] === "record" ? <SignalRecord /> : parts[1] === "bots" ? <StrategyBots /> : <Signals />;
    active = "signals";
  } else if (parts[0] === "learn") {
    page = <Learn parts={parts.slice(1)} />;
    active = "learn";
  } else if (parts[0] === "zones") {
    page = <Zones parts={parts.slice(1)} />;
    active = "zones";
  } else if (parts[0] === "truth") {
    page = <Truth />;
    active = "truth";
  } else if (parts[0] === "strategies") {
    page = <Strategies parts={parts.slice(1)} />;
    active = "strategies";
  } else if (parts[0] === "alerts") {
    page = <Alerts />;
    active = "";
  } else if (parts[0] === "liquidations") {
    page = <LiqMap symbol={parts[1]?.toUpperCase()} />;
    active = "charts";
  } else if (parts[0] === "practice") {
    page = <Practice parts={parts.slice(1)} />;
    active = "practice";
  } else if (parts[0] === "charts") {
    page = <Charts parts={parts.slice(1)} />;
    active = "charts";
  } else if (parts[0] === "app") {
    page = <AppDownload />;
    active = "";
  } else if (parts[0] === "privacy") {
    page = <PrivacyPage />;
    active = "";
  } else if (parts[0] === "refunds") {
    page = <RefundsPage />;
    active = "";
  } else if (parts[0] === "help" || parts[0] === "support") {
    page = <Support />;
    active = "";
  } else if (parts[0] === "bot") {
    page = <BotPage />;
    active = "bot";
  } else if (parts[0] === "account") {
    page = <Account />;
    active = "account";
  } else if (/^(signin|signup|forgot)(\?|$)/.test(parts[0]) || parts[0] === "me") {
    page = <SignIn />;
    active = "";
  } else if (parts[0] === "today") {
    page = <Today />;
    active = "today";
  } else if (parts[0] === "memes") {
    page = <Memes />;
    active = "memes";
  } else if (parts[0] === "whales") {
    page = <Whales />;
    active = "whales";
  } else if (parts[0] === "metals" || parts[0] === "forex") {
    page = <Metals />;
    active = "metals";
  } else if ((parts[0] === "" || parts[0] === "scanner") && ["/", "/index.html"].includes(location.pathname)) {
    // inside the Android app the home screen is the scanner alone (the long intro is for website visitors)
    page = inApp() ? <Scanner /> : <><Scanner /><WhenNear minHeight={900}><Suspense fallback={null}><Story /></Suspense></WhenNear><SeoHome /></>;
  } else {
    page = <NotFound />;
    active = "";
  }
  const title = parts[0] === "coin" && parts[2] ? `${parts[2].toUpperCase().replace(/USDT$/, "")} order flow & heatmap` : TITLES[parts[0]] ?? "Page not found";
  useEffect(() => {
    document.title = `${title} | FlowRadar`;
    const d = DESCRIPTIONS[parts[0]] ?? DESCRIPTIONS[""];
    document.querySelector('meta[name="description"]')?.setAttribute("content", d);
  }, [title]); // eslint-disable-line react-hooks/exhaustive-deps
  if (auth === "needed") return <Login />;
  return (
    <div className="app">
      <header className="topbar">
        <a className="brand" href="#/" aria-label="FlowRadar home">
          <RadarMark size={26} />
          <span>FlowRadar</span>
        </a>
        <nav>
          {[...NAV.slice(0, 2), ["radar", "#/radar", "Radar"] as [string,string,string], ["study", "#/study", "Study"] as [string,string,string], ...NAV.slice(2,4), ["memes", "#/memes", "Meme Tokens"] as [string,string,string], ["zones", "#/zones", "Live Zones"] as [string, string, string], ["charts", "#/charts", "Charts"] as [string, string, string], ["practice", "#/practice", "Practice"] as [string,string,string], ...NAV.slice(4, 6), ["strategies", "#/strategies", "Strategies"] as [string, string, string], ["learn", "#/learn", "Learn"] as [string, string, string], ["truth", "#/truth", "Truth Check"] as [string, string, string], ...NAV.slice(6)].map(([k, href, label]) => (
            <a key={k} className={active === k ? "on" : ""} href={href}>{label}</a>
          ))}
          {billing?.enabled && <a className={parts[0] === "pricing" ? "on" : ""} href="#/pricing">Pricing</a>}
        </nav>
        <div className="right">
          <a className={`helpbtn ${parts[0] === "help" || parts[0] === "support" ? "on" : ""}`} href="#/help" aria-label="Help, 24/7"><Icon name="help" size={16} /><span>Help</span></a>
          <UserButton />
          <PlanBadge />
          <AlertBell />
          <StatusDot />
          <LogoutButton />
        </div>
      </header>
      <ProblemBanner />
      <OfflineBanner />
      <main>
        <ErrorBoundary key={hash}><Suspense fallback={<PageSkeleton />}>{page}</Suspense></ErrorBoundary>
      </main>
      <MobileNav route={parts[0]} />
      <Toasts />
      <AppBanner />
      <AppUpdate />
      <Tour />
      {!inApp() && <SiteFooter />}
    </div>
  );
}
