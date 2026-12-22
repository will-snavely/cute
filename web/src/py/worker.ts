/// <reference lib="webworker" />
// Runs the cute Python library in the browser (Pyodide), for the hosted
// static app. Off the main thread, so loading Python never freezes the page.

export const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";

type Call = (name: string, argsJson: string) => string;

let ready: Promise<Call> | null = null;

async function start(wheelUrl: string): Promise<Call> {
  const { loadPyodide } = await import(/* @vite-ignore */ `${PYODIDE_URL}pyodide.mjs`);
  const py = await loadPyodide({ indexURL: PYODIDE_URL });
  await py.loadPackage(["pydantic", "pyyaml"]);
  const wheel = await fetch(wheelUrl);
  if (!wheel.ok) throw new Error(`couldn't load the cute library (${wheelUrl}: HTTP ${wheel.status})`);
  py.unpackArchive(await wheel.arrayBuffer(), "wheel");
  return py.runPython("from cute.web.service import call\ncall");
}

self.onmessage = async (event: MessageEvent) => {
  const { id, op, args, wheelUrl } = event.data;
  try {
    ready ??= start(wheelUrl).catch((error) => {
      ready = null; // let a later call try again, e.g. after a network blip
      throw error;
    });
    const call = await ready;
    postMessage({ id, result: JSON.parse(call(op, JSON.stringify(args ?? {}))) });
  } catch (error) {
    postMessage({ id, error: error instanceof Error ? error.message : String(error) });
  }
};
