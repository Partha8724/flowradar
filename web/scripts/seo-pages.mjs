// Builds the public, crawlable pages (no JavaScript needed) from web/seo/*.md, the home page's crawlable
// content (web/seo/home.md, put inside #root of dist/index.html), sitemap.xml and seo-pages.json.
// Every page says only what FlowRadar really does. Numbers that change (prices, whale trades) are filled in
// by the server when the page is requested, from the app's real data: see the <!--PLANS--> and <!--WHALES--> marks.
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

export const SITE = "https://flowradar.dpdns.org";
const root = fileURLToPath(new URL("../", import.meta.url));
const dist = join(root, "dist");
const src = join(root, "seo");
const EMAIL = "supportflowrader@gmail.com";

// ---------- tiny markdown ----------
export const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const inline = (s) =>
  esc(s)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, t, u) => {
      const link = `<a href="${u}">${t}</a>`;
      // Static pages also work without the CDN's email-decoding script.
      return u.startsWith("mailto:") ? `<!--email_off-->${link}<!--/email_off-->` : link;
    });
export const plain = (s) => s.replace(/\*\*(.+?)\*\*/g, "$1").replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
const slugify = (s) => plain(s).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

export function parse(text) {
  const m = text.replace(/\r\n/g, "\n").match(/^---\n([\s\S]*?)\n---\n([\s\S]*)$/);
  if (!m) throw new Error("missing front matter");
  const meta = {};
  for (const line of m[1].split("\n")) {
    const i = line.indexOf(":");
    if (i > 0) meta[line.slice(0, i).trim()] = line.slice(i + 1).trim();
  }
  return { meta, body: m[2].trim() };
}

/** Markdown subset -> HTML, plus the FAQ (### questions under "## Questions") and the H2 list. */
export function render(md, { lazyImages = true } = {}) {
  const blocks = md.split(/\n{2,}/);
  const out = [], faq = [], h2s = [];
  let inFaq = false, q = null;
  for (const raw of blocks) {
    const b = raw.trim();
    if (!b) continue;
    if (b.startsWith("## ")) {
      const t = b.slice(3).trim();
      inFaq = /^(questions|frequently asked questions)/i.test(t);
      q = null;
      h2s.push(t);
      out.push(`<h2 id="${slugify(t)}">${inline(t)}</h2>`);
    } else if (b.startsWith("### ")) {
      const t = b.slice(4).trim();
      out.push(`<h3>${inline(t)}</h3>`);
      if (inFaq) { q = { q: plain(t), a: [] }; faq.push(q); }
    } else if (/^- /.test(b)) {
      out.push(`<ul>${b.split(/\n(?=- )/).map((li) => `<li>${inline(li.replace(/^- /, "").replace(/\n\s*/g, " "))}</li>`).join("")}</ul>`);
      if (q) q.a.push(b.split(/\n(?=- )/).map((li) => plain(li.replace(/^- /, ""))).join(" "));
    } else if (/^\d+\. /.test(b)) {
      out.push(`<ol>${b.split(/\n(?=\d+\. )/).map((li) => `<li>${inline(li.replace(/^\d+\. /, "").replace(/\n\s*/g, " "))}</li>`).join("")}</ol>`);
      if (q) q.a.push(plain(b.replace(/\n/g, " ")));
    } else if (b.startsWith("> ")) {
      out.push(`<aside class="note">${b.split("\n").map((l) => `<p>${inline(l.replace(/^> ?/, ""))}</p>`).join("")}</aside>`);
    } else if (b.startsWith("![")) {
      const im = b.match(/^!\[([^\]]+)\]\((\S+) (\d+)x(\d+)\)(?:\n(.+))?$/s);
      if (!im) throw new Error(`bad image: ${b}`);
      const [, alt, url, w, h, cap] = im;
      const small = url.replace(/\.webp$/, "-640.webp"), mid = url.replace(/\.webp$/, "-960.webp");
      const set = small !== url && existsSync(join(root, "public", small)) && existsSync(join(root, "public", mid))
        ? ` srcset="${small} 640w, ${mid} 960w, ${url} ${w}w" sizes="(max-width: 760px) calc(100vw - 44px), 716px"` : "";
      out.push(`<figure><img src="${url}"${set} width="${w}" height="${h}" alt="${esc(alt)}"${lazyImages ? ' loading="lazy" decoding="async"' : ""}>${cap ? `<figcaption>${inline(cap)}</figcaption>` : ""}</figure>`);
    } else if (/^\[\[(\w+)\]\]$/.test(b)) {
      out.push(`<!--${b.slice(2, -2).toUpperCase()}-->`);
    } else {
      const t = b.replace(/\n\s*/g, " ");
      out.push(`<p>${inline(t)}</p>`);
      if (q) q.a.push(plain(t));
    }
  }
  return { html: out.join("\n"), faq: faq.map((x) => ({ q: x.q, a: x.a.join(" ") })), h2s };
}

export const words = (html) => html.replace(/<!--[\s\S]*?-->/g, " ").replace(/<(script|style)[\s\S]*?<\/\1>/g, " ").replace(/<[^>]+>/g, " ").split(/\s+/).filter((w) => /[A-Za-z0-9]/.test(w)).length;
const fmtDate = (d) => new Date(`${d}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

// ---------- pages ----------
export function loadPages() {
  const files = [
    ...readdirSync(src).filter((f) => f.endsWith(".md") && f !== "home.md"),
    ...readdirSync(join(src, "learn")).filter((f) => f.endsWith(".md")).map((f) => `learn/${f}`),
  ].sort();
  return files.map((f) => {
    const { meta, body } = parse(readFileSync(join(src, f), "utf8"));
    const path = meta.path || "/" + f.replace(/\.md$/, "");
    return { file: f, path, meta, body, ...render(body) };
  });
}

const css = (fonts) => `${fonts}
:root{--bg:#060708;--surface:#0f1114;--surface2:#15181c;--hair:#1c1f25;--hair2:#2a2e36;--text:#eceef2;--text2:#a3a9b3;--text3:#8a909b;--up:#1fc77e;--down:#f0616d;--paper:#fff;--ink:#08090b;--serif:"Instrument Serif",Georgia,serif;--sans:"Inter Variable",Inter,-apple-system,system-ui,sans-serif}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--text);font:17px/1.7 var(--sans);overflow-x:clip;-webkit-text-size-adjust:100%}
a{color:var(--text);text-decoration:underline;text-underline-offset:3px;text-decoration-color:#6b717c}a:hover{text-decoration-color:var(--text)}
a:focus-visible,summary:focus-visible{outline:2px solid var(--up);outline-offset:3px;border-radius:4px}
.skip{position:absolute;left:-999px}.skip:focus{left:12px;top:12px;background:var(--paper);color:var(--ink);padding:8px 12px;z-index:9}
.top{border-bottom:1px solid var(--hair)}.top .in{max-width:1080px;margin:0 auto;padding:16px 22px;display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}
.brand{font-weight:700;text-decoration:none;font-size:18px;display:flex;align-items:center;gap:9px}.brand svg{flex:none}
.top nav{display:flex;gap:6px 18px;flex-wrap:wrap}.top nav a{color:var(--text2);text-decoration:none;font-size:15px;padding:6px 0}.top nav a:hover{color:var(--text)}
.top nav a.go{color:var(--ink);background:var(--paper);border-radius:999px;padding:6px 14px;font-weight:600}
.wrap{max-width:760px;margin:0 auto;padding:28px 22px 72px}
.crumbs{font-size:14px;color:var(--text3);display:flex;gap:8px;flex-wrap:wrap}.crumbs a{color:var(--text3)}.crumbs span[aria-hidden]{opacity:.6}
h1{font:400 clamp(38px,6.4vw,60px)/1.04 var(--serif);letter-spacing:-.01em;margin:26px 0 16px;overflow-wrap:break-word;min-width:0}
h2{font:400 clamp(26px,3.6vw,34px)/1.15 var(--serif);margin:48px 0 10px}h3{font-size:18px;line-height:1.4;margin:28px 0 6px}
p,li{color:var(--text2)}strong{color:var(--text);font-weight:600}ul,ol{padding-left:22px}li{margin:6px 0}
.lede{font-size:19px;color:var(--text);margin:0 0 14px}.byline{font-size:14px;color:var(--text3);margin:0 0 26px}
.cta{display:inline-block;background:var(--paper);color:var(--ink);text-decoration:none;font-weight:600;padding:13px 22px;border-radius:999px;margin:6px 0}
.cta:focus-visible{outline-color:var(--paper)}.cta2{margin-left:14px;color:var(--text2)}
.note{border-left:2px solid var(--up);background:var(--surface);padding:6px 18px;margin:22px 0;border-radius:0 10px 10px 0}
figure{margin:30px 0}figure img{display:block;width:100%;height:auto;border-radius:12px;border:1px solid var(--hair)}figcaption{font-size:14px;color:var(--text3);margin-top:8px}
.end{margin-top:56px;padding:26px;border:1px solid var(--hair);border-radius:16px;background:var(--surface)}.end h2{margin-top:0}
.rel{display:grid;gap:4px;margin-top:14px}.rel a{color:var(--text2)}
.plans{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:14px;margin:22px 0}
.plan{border:1px solid var(--hair);border-radius:14px;padding:20px;background:var(--surface)}.plan h3{margin:0 0 4px}
.plan h2{font:600 18px/1.4 var(--sans);margin:0 0 4px}.plan .price{font:400 40px/1.1 var(--serif);color:var(--text);margin:6px 0}.plan ul{padding-left:18px;font-size:15px}
table{width:100%;border-collapse:collapse;font-size:15px;margin:16px 0;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:10px 8px;border-bottom:1px solid var(--hair)}
th{color:var(--text3);font-weight:500}.buy{color:var(--up)}.sell{color:var(--down)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.foot{border-top:1px solid var(--hair);margin-top:24px}.foot .in{max-width:1080px;margin:0 auto;padding:34px 22px 48px;display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:22px;font-size:14px}
.foot h2{font:600 14px/1.4 var(--sans);color:var(--text);margin:0 0 8px}.foot a{display:block;color:var(--text2);text-decoration:none;padding:3px 0}.foot a:hover{color:var(--text)}
.foot .legal{grid-column:1/-1;color:var(--text3);border-top:1px solid var(--hair);padding-top:18px}.foot .legal a{display:inline;text-decoration:underline}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}`;

const MARK = `<svg width="28" height="28" viewBox="0 0 64 64" aria-hidden="true"><defs><linearGradient id="fr-tile" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1c1f26"/><stop offset="1" stop-color="#07080a"/></linearGradient><linearGradient id="fr-up" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3ee09a"/><stop offset="1" stop-color="#16a866"/></linearGradient><radialGradient id="fr-glow" cx="0.68" cy="0.3" r="0.6"><stop offset="0" stop-color="#1fc77e" stop-opacity=".22"/><stop offset="1" stop-color="#1fc77e" stop-opacity="0"/></radialGradient></defs><rect width="64" height="64" rx="15" fill="url(#fr-tile)"/><rect width="64" height="64" rx="15" fill="url(#fr-glow)"/><rect x=".75" y=".75" width="62.5" height="62.5" rx="14.25" fill="none" stroke="#fff" stroke-opacity=".1" stroke-width="1.5"/><circle cx="32" cy="32" r="22" fill="none" stroke="#fff" stroke-opacity=".09" stroke-width="2"/><g stroke-linecap="round" stroke-width="2.4"><line x1="20" y1="34" x2="20" y2="48" stroke="#fff" stroke-opacity=".45"/><rect x="16" y="37" width="8" height="8" rx="2" fill="#fff" fill-opacity=".5"/><line x1="32" y1="23" x2="32" y2="47" stroke="#fff" stroke-opacity=".85"/><rect x="28" y="27" width="8" height="15" rx="2" fill="#fff" fill-opacity=".9"/><line x1="44" y1="11" x2="44" y2="45" stroke="#3ee09a"/><rect x="40" y="15" width="8" height="24" rx="2" fill="url(#fr-up)"/></g></svg>`;

function chrome(pages) {
  const by = (k) => pages.filter((p) => p.meta.kind === k);
  const header = `<a class="skip" href="#main">Skip to content</a>
<header class="top"><div class="in"><a class="brand" href="/">${MARK}FlowRadar</a>
<nav aria-label="Main"><a href="/whales">Whales</a><a href="/learn">Learn</a><a href="/pricing">Pricing</a><a href="/about">About</a><a class="go" href="/#/">Open the live scanner</a></nav></div></header>`;
  const footer = `<footer class="foot"><div class="in">
<nav aria-label="Tools"><h2>Tools</h2>${by("topic").map((p) => `<a href="${p.path}">${esc(p.meta.nav || p.meta.h1)}</a>`).join("")}<a href="/whales">Latest whale trades</a></nav>
<nav aria-label="Guides"><h2>Guides</h2><a href="/learn">All guides</a>${by("guide").map((p) => `<a href="${p.path}">${esc(p.meta.nav || p.meta.h1)}</a>`).join("")}</nav>
<nav aria-label="Company"><h2>FlowRadar</h2><a href="/about">About</a><a href="/pricing">Pricing</a><a href="/terms">Terms</a><a href="/privacy">Privacy</a><a href="/#/help">Help</a><a href="/#/app">Android app</a><a href="mailto:${EMAIL}">${EMAIL}</a></nav>
<p class="legal">FlowRadar is a data and software tool, not financial advice. Crypto trading is risky and you can lose money. Live data comes from Binance's public market feeds and MT5. <a href="/terms">Terms</a> and <a href="/privacy">Privacy</a>.</p>
</div></footer>`;
  return { header, footer };
}

const ld = (x) => `<script type="application/ld+json">${JSON.stringify(x).replace(/</g, "\\u003c")}</script>`;

export function jsonld(p, all) {
  const url = SITE + p.path;
  const out = [];
  const trail = [{ name: "FlowRadar", item: SITE + "/" }];
  if (p.meta.kind === "guide") trail.push({ name: "Learn", item: SITE + "/learn" });
  trail.push({ name: p.meta.crumb || p.meta.h1, item: url });
  out.push({ "@context": "https://schema.org", "@type": "BreadcrumbList",
    itemListElement: trail.map((t, i) => ({ "@type": "ListItem", position: i + 1, name: t.name, item: t.item })) });
  if (p.faq.length) {
    out.push({ "@context": "https://schema.org", "@type": "FAQPage",
      mainEntity: p.faq.map((f) => ({ "@type": "Question", name: f.q, acceptedAnswer: { "@type": "Answer", text: f.a } })) });
  }
  if (p.meta.kind === "guide") {
    out.push({ "@context": "https://schema.org", "@type": "Article", headline: p.meta.h1, description: p.meta.description,
      datePublished: p.meta.published || p.meta.updated, dateModified: p.meta.updated, mainEntityOfPage: url, inLanguage: "en",
      image: `${SITE}/og.png`, author: { "@type": "Organization", name: "FlowRadar team", url: `${SITE}/about` },
      publisher: { "@type": "Organization", name: "FlowRadar", logo: { "@type": "ImageObject", url: `${SITE}/icon-512.png` } } });
  }
  if (p.path === "/pricing") out.push("__APP_LD__");
  if (p.path === "/learn") {
    out.push({ "@context": "https://schema.org", "@type": "ItemList", itemListElement: all.filter((x) => x.meta.kind === "guide")
      .map((g, i) => ({ "@type": "ListItem", position: i + 1, url: SITE + g.path, name: g.meta.h1 })) });
  }
  return out;
}

function page(p, all, fonts, preload) {
  const { header, footer } = chrome(all);
  const url = SITE + p.path;
  const m = p.meta;
  const crumbs = [`<a href="/">FlowRadar</a>`];
  if (m.kind === "guide") crumbs.push(`<a href="/learn">Learn</a>`);
  crumbs.push(`<span aria-current="page">${esc(m.crumb || m.h1)}</span>`);
  const rel = (m.related || "").split(",").map((s) => s.trim()).filter(Boolean).map((path) => {
    const t = all.find((x) => x.path === path);
    if (!t) throw new Error(`${p.file}: related page ${path} does not exist`);
    return `<a href="${path}">${esc(t.meta.h1)}</a>`;
  });
  const guideList = p.path === "/learn" ? `<ul class="rel">${all.filter((x) => x.meta.kind === "guide").map((g) => `<li><a href="${g.path}"><strong>${esc(g.meta.h1)}</strong></a><br>${esc(g.meta.description)}</li>`).join("")}</ul>` : "";
  const byline = m.kind === "guide" ? `<p class="byline">By the FlowRadar team. Last updated <time datetime="${m.updated}">${fmtDate(m.updated)}</time>.</p>`
    : m.kind === "legal" ? `<p class="byline">Last updated <time datetime="${m.updated}">${fmtDate(m.updated)}</time>.</p>` : "";
  const ldBlocks = jsonld(p, all).map((x) => (x === "__APP_LD__" ? `<script type="application/ld+json">__APP_LD__</script>` : ld(x))).join("\n");
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(m.title)}</title>
<meta name="description" content="${esc(m.description)}">
<link rel="canonical" href="${url}">
<meta name="robots" content="index, follow, max-image-preview:large">
<meta name="theme-color" content="#060708">
${preload}
<link rel="icon" href="/favicon.ico" sizes="48x48"><link rel="icon" href="/icon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/apple-touch-icon.png"><link rel="manifest" href="/manifest.webmanifest">
<meta property="og:type" content="${m.kind === "guide" ? "article" : "website"}"><meta property="og:site_name" content="FlowRadar"><meta property="og:title" content="${esc(m.title)}">
<meta property="og:description" content="${esc(m.description)}"><meta property="og:url" content="${url}"><meta property="og:image" content="${SITE}/og.png">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="${esc(m.title)}"><meta name="twitter:description" content="${esc(m.description)}"><meta name="twitter:image" content="${SITE}/og.png">
${ldBlocks}
<style>${css(fonts)}</style>
</head>
<body>
${header}
<main id="main" class="wrap">
<nav class="crumbs" aria-label="Breadcrumb">${crumbs.join('<span aria-hidden="true">/</span>')}</nav>
<h1>${esc(m.h1)}</h1>
${m.lede ? `<p class="lede">${inline(m.lede)}</p>` : ""}
${byline}
${m.cta_url && m.kind !== "legal" ? `<p><a class="cta" href="${m.cta_url}">${esc(m.cta_text || "Open the live scanner")}</a></p>` : ""}
${p.html}
${guideList}
${m.cta_url || rel.length ? `<section class="end" aria-label="Next steps">
<h2>${esc(m.end_title || "See it live")}</h2>
${m.cta_url ? `<p><a class="cta" href="${m.cta_url}">${esc(m.cta_text || "Open the live scanner")}</a></p>` : ""}
${rel.length ? `<div class="rel">${rel.join("")}</div>` : ""}
</section>` : ""}
</main>
${footer}
</body>
</html>
`;
}

// ---------- home: crawlable content inside #root (the app moves it below the scanner when it starts) ----------
function home(all, fonts) {
  const { meta, body } = parse(readFileSync(join(src, "home.md"), "utf8"));
  const r = render(body);
  const html = `<div id="seo-home" class="seo"><h1>${esc(meta.h1)}</h1>
<p class="seo-lede">${inline(meta.lede)}</p>
<p><a class="cta" href="/#/">Open the live scanner</a></p>
${r.html}
</div>`;
  return { html, faq: r.faq, meta, words: words(html) };
}

export function build() {
  const assets = existsSync(join(dist, "assets")) ? readdirSync(join(dist, "assets")) : [];
  const serif = assets.find((f) => f.startsWith("instrument-serif-latin-400") && f.endsWith(".woff2"));
  const inter = assets.find((f) => f.startsWith("inter-latin-wght-normal") && f.endsWith(".woff2"));
  const fonts = [
    inter && `@font-face{font-family:"Inter Variable";src:url(/assets/${inter}) format("woff2-variations");font-weight:100 900;font-display:swap}`,
    serif && `@font-face{font-family:"Instrument Serif";src:url(/assets/${serif}) format("woff2");font-display:swap}`,
  ].filter(Boolean).join("");
  const preload = inter ? `<link rel="preload" href="/assets/${inter}" as="font" type="font/woff2" crossorigin>` : "";
  const pages = loadPages();
  for (const p of pages) {
    const dir = join(dist, p.path.slice(1));
    mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, "index.html"), page(p, pages, fonts, preload));
  }
  // home
  const h = home(pages, fonts);
  const idxPath = join(dist, "index.html");
  // keep the untouched Vite output (outside dist, so it is never served), so this script can run twice
  const shell = join(root, "node_modules", ".seo-index-shell.html");
  const cur = readFileSync(idxPath, "utf8");
  if (!cur.includes('id="seo-home"')) writeFileSync(shell, cur);
  let idx = readFileSync(shell, "utf8");
  if (!idx.includes('<div id="root"></div>')) throw new Error("index.html: empty #root not found");
  idx = idx.replace('<div id="root"></div>', `<div id="root">${h.html}</div>`);
  if (h.faq.length) {
    idx = idx.replace("</head>", `${ld({ "@context": "https://schema.org", "@type": "FAQPage",
      mainEntity: h.faq.map((f) => ({ "@type": "Question", name: f.q, acceptedAnswer: { "@type": "Answer", text: f.a } })) })}\n</head>`);
  }
  writeFileSync(idxPath, idx);
  // sitemap: each page's own "updated" date (kept in its file), never the build date
  const urls = [{ loc: SITE + "/", mod: h.meta.updated }, ...pages.map((p) => ({ loc: SITE + p.path, mod: p.meta.updated }))];
  writeFileSync(join(dist, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.map((u) => `  <url><loc>${u.loc}</loc><lastmod>${u.mod}</lastmod></url>`).join("\n")}
</urlset>
`);
  writeFileSync(join(dist, "seo-pages.json"), JSON.stringify(pages.map((p) => ({ path: p.path, h1: p.meta.h1, kind: p.meta.kind }))));
  return { pages, home: h };
}

// ---------- checks (fail the build when a page breaks a rule) ----------
export function check({ pages, home: h }) {
  const problems = [];
  const today = new Date().toISOString().slice(0, 10);
  const seen = { title: new Map(), description: new Map() };
  const limits = { topic: [700, 1000], guide: [1000, 1500] };
  for (const p of pages) {
    const m = p.meta;
    for (const k of ["title", "description", "h1", "updated", "kind"]) if (!m[k]) problems.push(`${p.file}: no ${k}`);
    if ((m.title || "").length > 60) problems.push(`${p.file}: title is ${m.title.length} characters (max 60)`);
    if ((m.description || "").length > 155) problems.push(`${p.file}: description is ${m.description.length} characters (max 155)`);
    if (m.updated > today) problems.push(`${p.file}: updated date ${m.updated} is in the future`);
    for (const k of ["title", "description"]) {
      if (seen[k].has(m[k])) problems.push(`${p.file}: same ${k} as ${seen[k].get(m[k])}`);
      seen[k].set(m[k], p.file);
    }
    const n = words(p.html);
    const lim = limits[m.kind];
    if (lim && (n < lim[0] || n > lim[1])) problems.push(`${p.file}: ${n} words (want ${lim[0]}-${lim[1]})`);
    if ((m.kind === "topic" || m.kind === "guide") && (p.faq.length < (m.kind === "topic" ? 5 : 3))) problems.push(`${p.file}: only ${p.faq.length} questions`);
    if (m.kind === "topic" && !/<img /.test(p.html)) problems.push(`${p.file}: no screenshot`);
    for (const im of p.html.matchAll(/<img src="([^"]+)"/g)) if (!existsSync(join(dist, im[1]))) problems.push(`${p.file}: missing image ${im[1]}`);
    for (const a of p.html.matchAll(/href="(\/[^"#]*)"/g)) {
      const path = a[1].replace(/\/$/, "") || "/";
      if (path !== "/" && !pages.some((x) => x.path === path) && !existsSync(join(dist, path))) problems.push(`${p.file}: link to missing page ${a[1]}`);
    }
  }
  if (h.words < 500 || h.words > 700) problems.push(`home.md: ${h.words} words (want 500-700)`);
  return problems;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const res = build();
  const problems = check(res);
  if (problems.length) {
    console.error("seo-pages: problems\n  " + problems.join("\n  "));
    process.exit(1);
  }
  console.log(`seo-pages: ${res.pages.length} pages, home ${res.home.words} words, sitemap.xml`);
  if (process.argv.includes("--words")) for (const p of res.pages) console.log(`  ${p.path} ${words(p.html)} words, ${p.faq.length} questions`);
}
