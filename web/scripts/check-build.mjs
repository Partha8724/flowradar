// Fails the build if a retired address (or anything else that must never ship) appears in the built site.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const dist = fileURLToPath(new URL("../dist/", import.meta.url));
const BANNED = ["support@flowradar.dpdns.org", "supportflowradar@mail.com"]; // retired addresses: the support address is supportflowrader@gmail.com
const bad = [];
function walk(dir) {
  for (const f of readdirSync(dir)) {
    const p = join(dir, f);
    if (statSync(p).isDirectory()) walk(p);
    else if (/\.(js|css|html|json|webmanifest|txt|svg)$/.test(p)) {
      const t = readFileSync(p, "utf8");
      for (const b of BANNED) if (t.includes(b)) bad.push(`${p}: ${b}`);
    }
  }
}
walk(dist);
if (bad.length) {
  console.error("check-build: banned text in the build output:\n" + bad.join("\n"));
  process.exit(1);
}
console.log("check-build: no banned text in the build output");
