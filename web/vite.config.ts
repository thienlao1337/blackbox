import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { viteSingleFile } from "vite-plugin-singlefile";

// `--mode demo` builds a self-contained page (JS and CSS inlined) that reads ./demo.json:
// used for the GitHub Pages demo. The normal build is served by the collector and calls /v1.
export default defineConfig(({ mode }) => ({
  base: "./",
  plugins: mode === "demo" ? [react(), viteSingleFile()] : [react()],
  define: { __DEMO__: JSON.stringify(mode === "demo") },
  server: { proxy: { "/v1": "http://127.0.0.1:7700" } },
  build: { outDir: mode === "demo" ? "dist-demo" : "dist", emptyOutDir: true },
  test: { environment: "node" },
}));
