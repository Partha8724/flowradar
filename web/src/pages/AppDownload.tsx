import { useEffect, useState } from "react";
import { apiGet } from "../api";
import { RadarMark } from "../components/Brand";
import { appVersion, compareVersions, inApp } from "../native";

interface AppInfo { url: string; version: string | null; size: number | null; sha256: string | null; signed: boolean | null; built: string | null }

const DOWNLOAD = "https://github.com/Partha8724/flowradar/releases/download/android-latest/FlowRadar.apk";
const mb = (n: number) => `${(n / 1_048_576).toFixed(1)} MB`;

/** What changed in the app itself (the live screens inside it update with the website, without a new download). */
const WHATS_NEW: { version: string; items: string[] }[] = [
  {
    version: "1.3",
    items: [
      "A new app layout: five tabs at the bottom (Markets, Today, Signals, Learn, More), like the apps you use every day",
      "Chart school is now a tab: live candles, patterns, support and resistance, EMA, SMA and RSI explained",
      "Everything on the website is one tap away in More: whales, forex and gold, AI bots, strategies, trading, the signal record, plans and help",
      "The back button closes menus, goes back a screen, and leaves the app from the first screen",
      "A lighter app: the website's footer and long intro are left out, so the live data comes first",
      "A soft tap you can feel when you switch tabs",
    ],
  },
  {
    version: "1.2",
    items: [
      "Chart school: live candles with every pattern, support, resistance, demand & supply zone and gap named and explained",
      "Liquidity finder: a heatmap of where stop orders and liquidations probably wait",
      "High-liquidity zones on every coin's money heatmap",
      "More honest bot results: targets fill at the target price, stops pay slippage",
      "Strategy pages show average win and loss, and the last 2 years on their own",
      "A premium look on every screen, and less memory use so the server stays up",
    ],
  },
  {
    version: "1.1",
    items: [
      "New FlowRadar logo, app icon and launch screen",
      "Dark from the first frame: no white flash, dark status and navigation bars",
      "A short vibration when a whale alert arrives",
      "Tells you inside the app when a newer version is ready",
      "New offline screen that reconnects by itself when the server wakes up",
    ],
  },
];

const FEATURES = [
  ["Live order flow", "Money bought and sold on every coin, refreshed every second."],
  ["Whale alerts", "Big trades and big wallet moves, with a sound and a vibration."],
  ["Heatmaps", "Where large orders wait in the order book, live."],
  ["Signals with reasons", "Entry, stop, targets and how the setup did before."],
  ["Chart school", "Learn to read candles, levels, liquidity and indicators on live charts."],
  ["Strategies on every coin", "Popular strategies tested on years of real prices."],
  ["Trade and test", "Trade with a Binance demo account, with a daily loss guard."],
  ["Bots tested in public", "Pretend-money results after fees, losses included."],
  ["Same account everywhere", "Your plan works in the app and on the website."],
];

/** #/app: the one official place to download the Android app, with every detail about the file. */
export default function AppDownload() {
  const [a, setA] = useState<AppInfo | null | "error">(null);
  const [have, setHave] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    apiGet<AppInfo>("/api/app").then(setA).catch(() => setA("error"));
    appVersion().then(setHave);
  }, []);
  const info = a && a !== "error" ? a : null;
  const loading = a === null;
  const updateReady = have && info?.version && compareVersions(info.version, have) > 0;
  const facts: [string, string][] = [
    ["Version", loading ? "Loading" : info?.version ?? "Not published yet"],
    ["Updated", loading ? "Loading" : info?.built ? new Date(info.built).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" }) : "Not known yet"],
    ["Size", loading ? "Loading" : info?.size ? mb(info.size) : "Not known yet"],
    ["Needs", "Android 5.1 or newer"],
    ["Permissions", "Internet only (no contacts, files, location or camera)"],
    ["Signed with the FlowRadar release key", loading ? "Loading" : info?.signed === true ? "Yes" : info?.signed === false ? "Not yet (test build: Android may warn before installing)" : "Not known yet"],
    ["Package name", "org.dpdns.flowradar"],
  ];
  return (
    <div className="page appdl">
      <section className="apphero">
        <div className="apphero-text">
          <RadarMark size={64} />
          <h1>FlowRadar for Android</h1>
          <p className="lede">The live order flow, whale alerts, heatmaps and signals in their own app, with alerts you can feel.</p>
          {inApp() ? (
            <p className="appyou">{updateReady ? <>You have {have}. <b>Version {info?.version} is ready.</b></> : <>You have the latest version{have ? ` (${have})` : ""}.</>}</p>
          ) : null}
          {(!inApp() || updateReady) && (
            <a className="btn-white appdlbtn" href={info?.url || DOWNLOAD} rel="noreferrer">
              {updateReady ? "Download the update" : "Download for Android"}
              <span>{[info?.version && `v${info.version}`, info?.size && mb(info.size), "APK"].filter(Boolean).join(", ")}</span>
            </a>
          )}
          <p className="appwarn small"><b>Only download the app from this page.</b> We never send the app by message, email or Telegram.</p>
        </div>
        <div className="appphone" aria-hidden="true">
          <div className="appphone-screen">
            <RadarMark size={92} />
            <span>FlowRadar</span>
          </div>
        </div>
      </section>

      <section className="appgrid">
        {FEATURES.map(([t, d]) => (
          <div key={t} className="card appfeat"><b>{t}</b><p className="muted small">{d}</p></div>
        ))}
      </section>

      <section className="card appsection">
        <h2>App details</h2>
        <dl className="appfacts">
          {facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
        </dl>
        <div className="appsha">
          <span className="small muted">SHA-256 checksum of the file</span>
          {info?.sha256 ? (
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <code>{info.sha256}</code>
              <button className="small" onClick={() => { navigator.clipboard?.writeText(info.sha256 as string); setCopied(true); window.setTimeout(() => setCopied(false), 1500); }}>{copied ? "Copied" : "Copy"}</button>
            </div>
          ) : <p className="small muted">{loading ? "Loading" : "The checksum appears here with the next published build."}</p>}
        </div>
      </section>

      <section className="card appsection">
        <h2>What's new</h2>
        {WHATS_NEW.map((w) => (
          <div key={w.version}>
            <h3>Version {w.version}</h3>
            <ul className="storyticks">{w.items.map((i) => <li key={i}>{i}</li>)}</ul>
          </div>
        ))}
        <p className="small muted">The live screens inside the app update together with the website, so new features usually arrive without a new download.</p>
      </section>

      <section className="cards2 appsteps">
        <div className="card appsection">
          <h2>Install</h2>
          <ol>
            <li>Tap <b>Download for Android</b> on your phone.</li>
            <li>Open the downloaded <b>FlowRadar.apk</b> (from the notification or the Downloads folder).</li>
            <li>If Android asks, allow <b>Install unknown apps</b> for your browser, then go back.</li>
            <li>Tap <b>Install</b>, then <b>Open</b>.</li>
          </ol>
        </div>
        <div className="card appsection">
          <h2>Update</h2>
          <ol>
            <li>The app tells you when a new version is ready.</li>
            <li>Download it from this page and install it over the old one.</li>
            <li>Your plan, starred coins and settings stay.</li>
          </ol>
          <h3>Check the file is ours</h3>
          <p className="small muted">On a computer, the checksum of your file must match the one above:{" "}
            <code>certutil -hashfile FlowRadar.apk SHA256</code> (Windows), <code>shasum -a 256 FlowRadar.apk</code> (Mac) or <code>sha256sum FlowRadar.apk</code> (Linux).</p>
        </div>
      </section>
    </div>
  );
}
