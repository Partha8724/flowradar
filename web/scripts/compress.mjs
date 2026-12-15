// Pre-compress the built files (.gz + .br) so the server can send them 3-5x smaller.
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { brotliCompressSync, gzipSync, constants } from "node:zlib";

// fileURLToPath gives a correct path on Windows too (URL.pathname would give "/C:/..." -> "C:\\C:\\...")
const dist = fileURLToPath(new URL("../dist/", import.meta.url));
const exts = [".js", ".css", ".html", ".svg", ".webmanifest", ".json"];
let n = 0;
function walk(dir) {
  for (const f of readdirSync(dir)) {
    const p = join(dir, f);
    if (statSync(p).isDirectory()) walk(p);
    else if (exts.some((e) => p.endsWith(e)) && statSync(p).size > 1024) {
      const buf = readFileSync(p);
      writeFileSync(p + ".gz", gzipSync(buf, { level: 9 }));
      writeFileSync(p + ".br", brotliCompressSync(buf, { params: { [constants.BROTLI_PARAM_QUALITY]: 11 } }));
      n++;
    }
  }
}
walk(dist);
console.log(`compressed ${n} files`);
