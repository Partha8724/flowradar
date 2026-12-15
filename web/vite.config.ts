import { defineConfig } from "vite";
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

// In development the API/WebSocket server runs on :8080
export default defineConfig({
  plugins: [react()],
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
