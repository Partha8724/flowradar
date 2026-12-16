import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { execSync } from "node:child_process";

// version stamp shown in the footer, so you can see which version a computer is running
function commit(): string {
  try {
    return execSync("git log -1 --format=%h", { stdio: ["ignore", "pipe", "ignore"] }).toString().trim();
  } catch {
    return "";
  }
}
const stamp = new Date().toISOString().slice(0, 16).replace("T", " ") + " UTC" + (commit() ? ` · ${commit()}` : "");

/**
 * Faster first paint: the page's own code and the main font start downloading at once, instead of after the
 * main script has run. Adds <link rel="preload"> for the Inter (latin) font and a tiny script that
 * modulepreloads the chunk of the page in the address (#/today -> Today-xxxx.js).
 */
function preloads(): Plugin {
  const ROUTES: Record<string, string[]> = { today: ["today"], whales: ["whales"], metals: ["forex", "metals"], bot: ["bot"], account: ["account"], coin: ["coin"], terms: ["terms"] };
  return {
    name: "flowradar-preloads",
    apply: "build",
    transformIndexHtml: {
      order: "post",
      handler(html, ctx) {
        const b = ctx.bundle ?? {};
        const map: Record<string, string> = {};
        let font = "";
        let display = "";
        for (const [file, out] of Object.entries(b)) {
          if (/inter-latin-wght-normal.*\.woff2$/.test(file)) font = file;
          if (/instrument-serif-latin-400-normal.*\.woff2$/.test(file)) display = file;
          const id = (out as { facadeModuleId?: string | null }).facadeModuleId ?? "";
          const m = /pages\/(\w+)\.tsx$/.exec(id);
          if (m) for (const r of ROUTES[m[1].toLowerCase()] ?? []) map[r] = "/" + file;
        }
        const tags = [];
        if (font) tags.push(`<link rel="preload" href="/${font}" as="font" type="font/woff2" crossorigin>`);
        if (display) tags.push(`<link rel="preload" href="/${display}" as="font" type="font/woff2" crossorigin>`);
        tags.push(`<script>(function(){var m=${JSON.stringify(map)};var k=location.hash.replace(/^#\\/?/,"").split("/")[0];if(m[k]){var l=document.createElement("link");l.rel="modulepreload";l.href=m[k];document.head.appendChild(l)}})()</script>`);
        return html.replace("</title>", "</title>\n    " + tags.join("\n    "));
      },
    },
  };
}

// In development the API/WebSocket server runs on :8080
export default defineConfig({
  plugins: [react(), preloads()],
  define: { __BUILD__: JSON.stringify(stamp) },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8080",
      "/ws": { target: "ws://localhost:8080", ws: true },
    },
  },
  build: { outDir: "dist", sourcemap: false },
});
