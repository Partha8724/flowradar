// Copies real coin logos (and currency flags) into public/ so the site serves them itself:
// no outside image hosts, cached like every other file.
//   public/coins/<SYMBOL>.svg  from @web3icons/core (MIT) with cryptocurrency-icons (CC0) as backup
//   public/flags/<cc>.svg      from flag-icons (MIT)
import { existsSync, mkdirSync, readdirSync, writeFileSync, copyFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const nm = join(root, "node_modules");
const outCoins = join(root, "public", "coins");
const outFlags = join(root, "public", "flags");
mkdirSync(outCoins, { recursive: true });
mkdirSync(outFlags, { recursive: true });

let n = 0;
// 1) backup set first, then the newer set overwrites it
const cc = join(nm, "cryptocurrency-icons", "svg", "color");
if (existsSync(cc)) {
  for (const f of readdirSync(cc)) {
    if (!f.endsWith(".svg") || f === "generic.svg") continue;
    copyFileSync(join(cc, f), join(outCoins, f.replace(".svg", "").toUpperCase() + ".svg"));
    n++;
  }
}
const w3 = join(nm, "@web3icons", "core", "dist", "svgs", "tokens", "background");
if (existsSync(w3)) {
  for (const f of readdirSync(w3)) {
    if (!f.endsWith(".svg.js")) continue;
    const sym = f.replace(".svg.js", "");
    if (!/^[A-Z0-9]+$/.test(sym)) continue;
    const mod = await import(pathToFileURL(join(w3, f)).href);
    const svg = String(mod.default || "").trim();
    if (!svg.startsWith("<svg")) continue;
    writeFileSync(join(outCoins, `${sym}.svg`), svg.replace(/\s*class="web3icons"/, ""));
    n++;
  }
}
// gold / silver: simple metal coins (no real-world logo exists)
const metal = (a, b, t) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="24" height="24" fill="url(#g)"/><text x="12" y="15.6" font-family="Inter,Arial,sans-serif" font-size="9.5" font-weight="700" text-anchor="middle" fill="#2b2112" fill-opacity=".85">${t}</text></svg>`;
writeFileSync(join(outCoins, "XAU.svg"), metal("#f6d77a", "#b8860b", "Au"));
writeFileSync(join(outCoins, "XAG.svg"), metal("#f2f4f7", "#8e9399", "Ag"));

let f = 0;
const flags = join(nm, "flag-icons", "flags", "1x1");
if (existsSync(flags)) {
  for (const file of readdirSync(flags)) {
    copyFileSync(join(flags, file), join(outFlags, file));
    f++;
  }
}
console.log(`coin icons: ${n} logos, ${f} flags`);
