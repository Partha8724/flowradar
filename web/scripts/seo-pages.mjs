// Builds plain, fast, crawlable pages for the topics people search for, plus sitemap.xml.
// Every page says only what FlowRadar really does. Each links into the live app.
import { mkdirSync, readdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const SITE = "https://flowradar.dpdns.org";
const dist = fileURLToPath(new URL("../dist/", import.meta.url));
const today = new Date().toISOString().slice(0, 10);
const serif = readdirSync(join(dist, "assets")).find((f) => f.startsWith("instrument-serif") && f.endsWith(".woff2"));
const fontFace = serif ? `@font-face{font-family:"Instrument Serif";src:url(/assets/${serif}) format("woff2");font-display:swap}` : "";

const PAGES = [
  {
    slug: "crypto-order-flow",
    title: "Live crypto order flow scanner: buy and sell pressure for every coin",
    h1: "Live crypto order flow, for every coin",
    desc: "See who is buying and who is selling on Binance right now: market buys vs market sells in USD for 1m, 5m, 15m and 1h, for every coin, updated every second.",
    app: "#/", cta: "Open the live scanner",
    body: [
      "Order flow is the money that hits the market with market orders. When buyers spend more than sellers, price usually has to move up to find sellers, and the other way round.",
      "FlowRadar reads every trade on Binance as it happens and adds it up per coin: how many dollars were bought, how many were sold, and the difference (net flow) over the last 1 minute, 5 minutes, 15 minutes and 1 hour.",
      "The scanner sorts every coin by where the most one-sided money is moving, shows volume compared with normal, whale trades and the orders waiting in the book. BTC and ETH are live for free.",
    ],
    faq: [
      ["What is crypto order flow?", "The money that buys or sells at market right now. FlowRadar counts market buys and market sells in USD for every coin on Binance."],
      ["Is it live?", "Yes. Every trade is counted as it happens and the page refreshes every second."],
      ["Is this financial advice?", "No. FlowRadar is a data and software tool. Order flow shows what traders did, not what they will do."],
    ],
  },
  {
    slug: "whale-alerts",
    title: "Crypto whale alerts: big Bitcoin and altcoin trades, live",
    h1: "Crypto whale alerts, the moment they happen",
    desc: "Live whale trades on Binance: single trades far bigger than normal for each coin, with side, size and price. Alerts with sound or desktop notifications.",
    app: "#/whales", cta: "See whale trades",
    body: [
      "A whale trade is one single trade far bigger than normal for that coin. FlowRadar sets the size per coin from its daily volume, so a whale on a small coin is not the same dollar amount as a whale on Bitcoin.",
      "Every whale trade shows the coin, whether it bought or sold, the size in USD and the price. You can filter by coin, side and size, and turn on alerts with sound or desktop notifications, or only for the coins you starred.",
      "Big resting orders in the order book are tracked separately as big orders: placed, filled or pulled.",
    ],
    faq: [
      ["What counts as a whale trade?", "A single trade at or above the coin's whale size, which FlowRadar sets from that coin's daily trading volume."],
      ["Can I get alerts?", "Yes, in the browser: a message, a sound, or a desktop notification when the tab is hidden."],
      ["Is it free?", "Free visitors see the last whale trades 15 minutes late. The live feed is in the Lite and Pro plans."],
    ],
  },
  {
    slug: "order-book-heatmap",
    title: "Order book heatmap for Bitcoin and altcoins, live",
    h1: "Order book heatmap: see where orders are waiting",
    desc: "A live order book heatmap for Binance coins: bright bands show where big buy and sell orders are waiting, so you can see support and resistance form in real time.",
    app: "#/coin/spot/BTCUSDT", cta: "Open the BTC heatmap",
    body: [
      "An order book heatmap paints the orders waiting to buy and sell at each price over time. Bright bands are large resting orders. Price often stalls at a bright band and moves quickly through dark areas.",
      "FlowRadar builds the heatmap from Binance's live order book, with the live trades and whale trades drawn on top, so you can see when a big order gets filled or pulled.",
      "Each coin page also shows candles with real bought and sold volume, and the big orders waiting 10 seconds or longer.",
    ],
    faq: [
      ["What does a bright band mean?", "Many orders are waiting at that price. It often acts like a floor or a ceiling until it is filled or pulled."],
      ["Which coins have a heatmap?", "Coins with a full order book on the server. BTC and ETH are free; every other coin is in the paid plans."],
    ],
  },
  {
    slug: "bitcoin-buy-sell-pressure",
    title: "Bitcoin buy and sell pressure, live (BTC order flow)",
    h1: "Bitcoin buy and sell pressure, live",
    desc: "Live BTC buy vs sell pressure from every Binance trade: dollars bought and sold in the last minute, 5 minutes, 15 minutes and hour, plus the order book balance.",
    app: "#/coin/spot/BTCUSDT", cta: "Open live BTC order flow",
    body: [
      "Buy pressure is the money buying Bitcoin with market orders; sell pressure is the money selling. FlowRadar adds up every BTC trade on Binance and shows both, side by side, for four time windows.",
      "Next to it you see the order book balance (how much money is waiting to buy versus sell near the price, averaged over 10 seconds so it does not flicker), whale trades and the heatmap.",
      "BTC is free to watch live, with no account.",
    ],
    faq: [
      ["Do I need an account?", "No. BTC and ETH are live for free with no account and no email."],
      ["Where does the data come from?", "From Binance's public live trade and order book feeds."],
    ],
  },
  {
    slug: "ai-trading-bots",
    title: "AI crypto trading bots tested live with paper money, results after fees",
    h1: "AI trading bots, tested live in public",
    desc: "Watch AI and strategy trading bots trade the live crypto market with pretend money. Every result is after fees, losses included, and a bot is only ranked after enough trades.",
    app: "#/bot/arena", cta: "Open the Bot Arena",
    body: [
      "FlowRadar's bots trade the live market with pretend money, around the clock. Every result is after real trading fees, and losing trades are shown as clearly as winning ones.",
      "A bot is only ranked after 20 closed trades with a total above zero. Until then it shows as warming up, so a lucky start never looks like a proven bot.",
      "Results are simulated. Past results do not predict future results, and this is not financial advice.",
    ],
    faq: [
      ["Do the bots trade real money?", "No. They trade pretend money on the live market so anyone can see how they really do."],
      ["How are bots ranked?", "Only bots with 20 or more closed trades and a total above zero are ranked, by average profit per trade after fees."],
    ],
  },
  {
    slug: "gold-order-flow",
    title: "Gold order flow (XAUUSD) and forex, live from MT5 and Binance",
    h1: "Gold and forex order flow",
    desc: "Live gold (XAUUSD), silver and forex prices from MT5 next to real exchange order flow on Binance, with buy and sell pressure and the order book.",
    app: "#/forex", cta: "Open Forex and gold",
    body: [
      "Forex has no central exchange, so there is no single volume number. FlowRadar shows broker prices from MT5 next to real exchange order flow for gold on Binance, so you can see the money moving on an exchange.",
      "You get the price, spread and tick activity from MT5, and bought vs sold dollars, the order book balance and whale trades from Binance.",
      "Free visitors see prices 15 minutes late; live order flow is in the Pro plan.",
    ],
    faq: [
      ["Why combine MT5 and Binance?", "MT5 gives the broker's forex price; Binance gives real exchange buy and sell volume for gold. Together they show more than either alone."],
    ],
  },
];

const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function html(p) {
  const url = `${SITE}/${p.slug}`;
  const ld = [
    { "@context": "https://schema.org", "@type": "WebPage", name: p.title, description: p.desc, url, inLanguage: "en", dateModified: today,
      isPartOf: { "@type": "WebSite", name: "FlowRadar", url: SITE + "/" } },
    { "@context": "https://schema.org", "@type": "BreadcrumbList", itemListElement: [
      { "@type": "ListItem", position: 1, name: "FlowRadar", item: SITE + "/" },
      { "@type": "ListItem", position: 2, name: p.h1, item: url }] },
    { "@context": "https://schema.org", "@type": "FAQPage", mainEntity: p.faq.map(([q, a]) => ({ "@type": "Question", name: q, acceptedAnswer: { "@type": "Answer", text: a } })) },
  ];
  const others = PAGES.filter((x) => x.slug !== p.slug).map((x) => `<a href="/${x.slug}">${esc(x.h1)}</a>`).join("");
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(p.title)} | FlowRadar</title>
<meta name="description" content="${esc(p.desc)}">
<link rel="canonical" href="${url}">
<meta name="robots" content="index, follow, max-image-preview:large">
<meta name="theme-color" content="#060708">
<link rel="icon" href="/favicon.ico" sizes="48x48"><link rel="icon" href="/icon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta property="og:type" content="article"><meta property="og:site_name" content="FlowRadar"><meta property="og:title" content="${esc(p.title)}">
<meta property="og:description" content="${esc(p.desc)}"><meta property="og:url" content="${url}"><meta property="og:image" content="${SITE}/og.png">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="${esc(p.title)}"><meta name="twitter:image" content="${SITE}/og.png">
${ld.map((x) => `<script type="application/ld+json">${JSON.stringify(x)}</script>`).join("\n")}
<style>
${fontFace}
:root{--bg:#060708;--surface:#0f1114;--hair:#1c1f25;--text:#eceef2;--text2:#9399a4;--text3:#7d8490;--up:#1fc77e;--paper:#fff;--ink:#08090b}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--text);font:17px/1.65 Inter,-apple-system,system-ui,sans-serif;overflow-x:clip}
a{color:var(--text)}a:focus-visible{outline:2px solid var(--up);outline-offset:3px}
.wrap{max-width:760px;margin:0 auto;padding:28px 22px 64px}
nav.top{display:flex;justify-content:space-between;align-items:center;gap:12px;padding-bottom:28px;border-bottom:1px solid var(--hair)}
nav.top a{text-decoration:none;font-weight:700}nav.top .links a{font-weight:500;color:var(--text2);margin-left:18px}
h1{font:400 clamp(36px,6vw,58px)/1.05 "Instrument Serif",Georgia,serif;letter-spacing:-.01em;margin:40px 0 14px}
.lede{color:var(--text2);font-size:19px;margin:0 0 26px}
.cta{display:inline-block;background:var(--paper);color:var(--ink);text-decoration:none;font-weight:600;padding:13px 22px;border-radius:999px}
p{color:var(--text2)}h2{font-size:20px;margin:40px 0 8px}
details{border-top:1px solid var(--hair);padding:12px 0}summary{cursor:pointer;font-weight:600}
.more{display:grid;gap:8px;margin-top:10px}.more a{color:var(--text2)}
footer{margin-top:48px;padding-top:20px;border-top:1px solid var(--hair);font-size:14px;color:var(--text3)}
</style>
</head>
<body>
<div class="wrap">
<nav class="top"><a href="/">FlowRadar</a><span class="links"><a href="/#/">Scanner</a><a href="/#/whales">Whales</a><a href="/#/pricing">Pricing</a></span></nav>
<main>
<h1>${esc(p.h1)}</h1>
<p class="lede">${esc(p.desc)}</p>
<a class="cta" href="/${p.app}">${esc(p.cta)}</a>
${p.body.map((b) => `<p>${esc(b)}</p>`).join("\n")}
<h2>Questions</h2>
${p.faq.map(([q, a]) => `<details><summary>${esc(q)}</summary><p>${esc(a)}</p></details>`).join("\n")}
<h2>More from FlowRadar</h2>
<div class="more">${others}</div>
</main>
<footer>FlowRadar is a data and software tool, not financial advice. Trading is risky. Data from Binance public market feeds and MT5. <a href="/#/terms">Terms</a> · <a href="/#/privacy">Privacy</a></footer>
</div>
</body>
</html>
`;
}

for (const p of PAGES) {
  mkdirSync(join(dist, p.slug), { recursive: true });
  writeFileSync(join(dist, p.slug, "index.html"), html(p));
}
const urls = [{ loc: SITE + "/", pri: "1.0" }, ...PAGES.map((p) => ({ loc: `${SITE}/${p.slug}`, pri: "0.8" }))];
writeFileSync(join(dist, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.map((u) => `  <url><loc>${u.loc}</loc><lastmod>${today}</lastmod><changefreq>daily</changefreq><priority>${u.pri}</priority></url>`).join("\n")}
</urlset>
`);
writeFileSync(join(dist, "seo-pages.json"), JSON.stringify(PAGES.map((p) => ({ slug: p.slug, h1: p.h1 }))));
console.log(`seo-pages: ${PAGES.length} pages + sitemap.xml`);
