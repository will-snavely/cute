/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { defineConfig } from "vite";

/**
 * The cute wheel for the in-browser (Pyodide) build, if one was put in
 * public/py/ (`pip wheel --no-deps -w web/public/py .`). Its hash goes in
 * the URL so browsers pick up a new build of the same version.
 */
function bundledWheel(): string {
  const dir = new URL("./public/py/", import.meta.url);
  if (!existsSync(dir)) return "";
  const wheel = readdirSync(dir).find((f) => /^cute-.*\.whl$/.test(f));
  if (!wheel) return "";
  const hash = createHash("sha256").update(readFileSync(new URL(wheel, dir))).digest("hex").slice(0, 12);
  return `py/${wheel}?v=${hash}`;
}

export default defineConfig(({ mode }) => {
  const wheel = bundledWheel();
  if (process.env.VITE_BACKEND === "pyodide" && mode === "production" && !wheel) {
    throw new Error("VITE_BACKEND=pyodide needs the cute wheel in web/public/py/ (pip wheel --no-deps -w web/public/py .)");
  }
  return {
    plugins: [react()],
    // Relative asset paths: works at a site's root (`cute serve`) and under
    // a project path (https://<user>.github.io/cute/).
    base: "./",
    define: { __CUTE_WHEEL__: JSON.stringify(wheel) },
    // By default the build goes into the Python package, for `cute serve`.
    build: { outDir: "../src/cute/web/static", emptyOutDir: true },
    worker: { format: "es" },
    server: { proxy: { "/api": "http://127.0.0.1:8000" } },
    test: { environment: "jsdom" },
  };
});
