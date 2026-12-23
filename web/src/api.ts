// The library's operations, from one of two places:
//
// - "server" (default): the cute Python API (`cute serve`).
// - "pyodide": the same Python code running in the browser, for the hosted
//   static app (GitHub Pages). Chosen at build time with VITE_BACKEND=pyodide.

import type { ApiIssue, CheckResult, ExportResult, GoogleConfig, JsonSchema, QlcExportResult, Show } from "./types";

export type Format = "yaml" | "json";
type RelativeTo = "show" | "media";

interface Backend {
  config(): Promise<{ google: GoogleConfig | null }>;
  schema(): Promise<JsonSchema>;
  check(show: Show): Promise<CheckResult>;
  parse(text: string, format: Format): Promise<CheckResult>;
  format(show: Show, format: Format): Promise<{ text: string; valid: boolean }>;
  exportQLab(show: Show, mediaRoot: string | null, relativeTo: RelativeTo): Promise<ExportResult | CheckResult>;
  exportQLC(show: Show): Promise<QlcExportResult | CheckResult>;
}

async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok && response.status !== 422) {
    throw new Error(`${path}: HTTP ${response.status}`);
  }
  return response.json() as Promise<T>;
}

const serverBackend: Backend = {
  config: () => request("/api/config"),
  schema: () => request("/api/schema"),
  check: (show) => request("/api/check", { show }),
  parse: (text, format) => request("/api/parse", { text, format }),
  format: (show, format) => request("/api/format", { show, format }),
  exportQLab: (show, media_root, relative_to) => request("/api/export/qlab", { show, media_root, relative_to }),
  exportQLC: (show) => request("/api/export/qlc", { show }),
};

function googleFromEnv(): GoogleConfig | null {
  const env = import.meta.env;
  if (!env.VITE_GOOGLE_CLIENT_ID) return null;
  return {
    client_id: env.VITE_GOOGLE_CLIENT_ID,
    api_key: env.VITE_GOOGLE_API_KEY ?? "",
    app_id: env.VITE_GOOGLE_APP_ID ?? "",
  };
}

function pyodideBackend(): Backend {
  const worker = new Worker(new URL("./py/worker.ts", import.meta.url), { type: "module" });
  const wheelUrl = new URL(__CUTE_WHEEL__, document.baseURI).href;
  const pending = new Map<number, { resolve: (v: any) => void; reject: (e: Error) => void }>();
  let next = 0;
  worker.onmessage = (event: MessageEvent) => {
    const { id, result, error } = event.data;
    const p = pending.get(id);
    if (!p) return;
    pending.delete(id);
    if (error) p.reject(new Error(error));
    else p.resolve(result);
  };
  const run = <T>(op: string, args?: object): Promise<T> =>
    new Promise((resolve, reject) => {
      const id = next++;
      pending.set(id, { resolve, reject });
      worker.postMessage({ id, op, args, wheelUrl });
    });
  return {
    config: async () => ({ google: googleFromEnv() }),
    schema: () => run("schema"),
    check: (show) => run("check", { show }),
    parse: (text, format) => run("parse", { text, format }),
    format: (show, format) => run("format", { show, format }),
    exportQLab: (show, media_root, relative_to) => run("export_qlab", { show, media_root, relative_to }),
    exportQLC: (show) => run("export_qlc", { show }),
  };
}

export const inBrowser = import.meta.env.VITE_BACKEND === "pyodide";

let backend: Backend | null = null;
const get = (): Backend => (backend ??= inBrowser ? pyodideBackend() : serverBackend);

export const api = {
  config: () => get().config(),
  schema: () => get().schema(),
  check: (show: Show) => get().check(show),
  parse: (text: string, format: Format) => get().parse(text, format),
  format: (show: Show, format: Format) => get().format(show, format),
  /** The script, or the show's problems (each tied to its cue) if it can't be exported yet. */
  async exportQLab(
    show: Show,
    mediaRoot: string | null,
    relativeTo: RelativeTo,
  ): Promise<{ result: ExportResult } | { problems: ApiIssue[] }> {
    const result = await get().exportQLab(show, mediaRoot, relativeTo);
    return "script" in result ? { result } : { problems: result.errors };
  },
  /** The zipped workspace, or the show's problems if it can't be exported yet. */
  async exportQLC(show: Show): Promise<{ result: QlcExportResult } | { problems: ApiIssue[] }> {
    const result = await get().exportQLC(show);
    return "archive" in result ? { result } : { problems: result.errors };
  },
};

export function formatFor(fileName: string): Format {
  return /\.json$/i.test(fileName) ? "json" : "yaml";
}
