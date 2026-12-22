/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "pyodide" for the hosted static app; otherwise the app talks to `cute serve`. */
  readonly VITE_BACKEND?: string;
  readonly VITE_GOOGLE_CLIENT_ID?: string;
  readonly VITE_GOOGLE_API_KEY?: string;
  readonly VITE_GOOGLE_APP_ID?: string;
}

/** The cute wheel's path in the built site (public/py/), with a cache-busting hash; "" if not bundled. */
declare const __CUTE_WHEEL__: string;
