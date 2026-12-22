import type { CheckResult, ExportResult, GoogleConfig, JsonSchema, Show } from "./types";

export type Format = "yaml" | "json";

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

export const api = {
  config: () => request<{ google: GoogleConfig | null }>("/api/config"),
  schema: () => request<JsonSchema>("/api/schema"),
  check: (show: Show) => request<CheckResult>("/api/check", { show }),
  parse: (text: string, format: Format) => request<CheckResult>("/api/parse", { text, format }),
  format: (show: Show, format: Format) =>
    request<{ text: string; valid: boolean }>("/api/format", { show, format }),
  async exportQLab(show: Show, media_root: string | null, relative_to: "show" | "media") {
    const result = await request<ExportResult | CheckResult>("/api/export/qlab", {
      show,
      media_root,
      relative_to,
    });
    if ("script" in result) return result;
    throw new Error(result.errors.map((e) => e.message).join("\n") || "the show has problems");
  },
};

export function formatFor(fileName: string): Format {
  return /\.json$/i.test(fileName) ? "json" : "yaml";
}
