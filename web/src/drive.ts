// Google Drive, straight from the browser.
//
// Sign-in uses Google Identity Services' token client with the `drive.file`
// scope: the app only sees files the user picks with Google's file picker or
// that the app created. The access token stays in this page's memory; the
// cute server never sees it.

import type { GoogleConfig } from "./types";

const SCOPE = "https://www.googleapis.com/auth/drive.file";
const DRIVE = "https://www.googleapis.com/drive/v3";
const UPLOAD = "https://www.googleapis.com/upload/drive/v3";

declare global {
  interface Window {
    google?: any;
    gapi?: any;
  }
}

export interface DriveFile {
  id: string;
  name: string;
  /** The folder it's in, if known: new copies are saved next to it. */
  parent?: string;
}

export type MediaKind = "audio" | "video" | "image";

/** What the picker lists for each kind of cue. (The picker matches exact MIME types, no wildcards.) */
const MEDIA_TYPES: Record<MediaKind, string[]> = {
  audio: [
    "audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave", "audio/mpeg", "audio/mp3", "audio/aiff",
    "audio/x-aiff", "audio/flac", "audio/x-flac", "audio/ogg", "audio/mp4", "audio/x-m4a", "audio/aac",
    "audio/x-caf",
  ],
  video: [
    "video/mp4", "video/quicktime", "video/x-msvideo", "video/webm", "video/x-matroska", "video/mpeg",
    "video/x-m4v",
  ],
  image: ["image/png", "image/jpeg", "image/gif", "image/tiff", "image/bmp", "image/webp", "image/heic"],
};

export function isMediaKind(type: string): type is MediaKind {
  return type in MEDIA_TYPES;
}

const MEDIA_LABELS: Record<MediaKind, string> = { audio: "Audio", video: "Video", image: "Images" };

const scripts = new Map<string, Promise<void>>();

function loadScript(src: string): Promise<void> {
  let promise = scripts.get(src);
  if (!promise) {
    promise = new Promise((resolve, reject) => {
      const el = document.createElement("script");
      el.src = src;
      el.async = true;
      el.onload = () => resolve();
      el.onerror = () => reject(new Error(`couldn't load ${src}`));
      document.head.appendChild(el);
    });
    scripts.set(src, promise);
  }
  return promise;
}

export class Drive {
  private token: string | null = null;
  private expires = 0;
  private tokenClient: any = null;
  private pickerReady: Promise<void> | null = null;

  constructor(private config: GoogleConfig) {}

  get signedIn(): boolean {
    return this.token !== null && Date.now() < this.expires;
  }

  /** Ask Google for an access token; shows Google's consent popup the first time. */
  async signIn(prompt: "" | "consent" = ""): Promise<void> {
    await loadScript("https://accounts.google.com/gsi/client");
    const google = window.google;
    await new Promise<void>((resolve, reject) => {
      this.tokenClient = google.accounts.oauth2.initTokenClient({
        client_id: this.config.client_id,
        scope: SCOPE,
        callback: (response: any) => {
          if (response.error) {
            reject(new Error(response.error_description || response.error));
            return;
          }
          this.token = response.access_token;
          this.expires = Date.now() + (Number(response.expires_in) - 60) * 1000;
          resolve();
        },
        error_callback: (error: any) => reject(new Error(error?.message || "sign-in was cancelled")),
      });
      this.tokenClient.requestAccessToken({ prompt });
    });
  }

  signOut(): void {
    if (this.token) window.google?.accounts.oauth2.revoke(this.token, () => {});
    this.token = null;
    this.expires = 0;
  }

  private async accessToken(): Promise<string> {
    if (!this.signedIn) await this.signIn();
    return this.token!;
  }

  private async call(url: string, init: RequestInit = {}): Promise<Response> {
    const token = await this.accessToken();
    const response = await fetch(url, {
      ...init,
      headers: { ...(init.headers ?? {}), Authorization: `Bearer ${token}` },
    });
    if (!response.ok) {
      let message = `HTTP ${response.status}`;
      try {
        message = (await response.json()).error?.message ?? message;
      } catch {
        // not JSON
      }
      if (response.status === 401) this.token = null;
      throw new Error(`Google Drive: ${message}`);
    }
    return response;
  }

  private async picker(build: (google: any) => any): Promise<any | null> {
    if (!this.pickerReady) {
      this.pickerReady = loadScript("https://apis.google.com/js/api.js").then(
        () => new Promise<void>((resolve) => window.gapi.load("picker", () => resolve())),
      );
    }
    await this.pickerReady;
    const token = await this.accessToken();
    const google = window.google;
    return new Promise((resolve) => {
      const builder = build(google)
        .setOAuthToken(token)
        .setCallback((data: any) => {
          const action = data[google.picker.Response.ACTION];
          if (action === google.picker.Action.PICKED) resolve(data[google.picker.Response.DOCUMENTS][0]);
          else if (action === google.picker.Action.CANCEL) resolve(null);
        });
      if (this.config.api_key) builder.setDeveloperKey(this.config.api_key);
      if (this.config.app_id) builder.setAppId(this.config.app_id);
      builder.build().setVisible(true);
    });
  }

  /** Let the user choose a show file. */
  async pickFile(): Promise<DriveFile | null> {
    const doc = await this.picker((google) => {
      const view = new google.picker.DocsView(google.picker.ViewId.DOCS)
        .setMimeTypes("application/x-yaml,text/yaml,application/yaml,application/json,text/plain,application/octet-stream")
        .setMode(google.picker.DocsViewMode.LIST);
      return new google.picker.PickerBuilder().addView(view).setTitle("Open a show");
    });
    return doc ? { id: doc.id, name: doc.name, parent: doc.parentId } : null;
  }

  /**
   * Let the user choose a media file for a cue: audio, video or image files
   * first, with every file in a second tab. Picking it also gives the app
   * (drive.file) access to that file.
   */
  async pickMedia(kind: MediaKind): Promise<DriveFile | null> {
    const doc = await this.picker((google) => {
      const media = new google.picker.DocsView(google.picker.ViewId.DOCS)
        .setMimeTypes(MEDIA_TYPES[kind].join(","))
        .setIncludeFolders(true)
        .setMode(google.picker.DocsViewMode.LIST)
        .setLabel(MEDIA_LABELS[kind]);
      const all = new google.picker.DocsView(google.picker.ViewId.DOCS)
        .setIncludeFolders(true)
        .setMode(google.picker.DocsViewMode.LIST)
        .setLabel("All files");
      return new google.picker.PickerBuilder()
        .addView(media)
        .addView(all)
        .setTitle(`Choose ${kind === "image" ? "an image" : `the ${kind} file`}`);
    });
    return doc ? { id: doc.id, name: doc.name, parent: doc.parentId } : null;
  }

  /** Let the user choose a folder; null if they cancel. */
  async pickFolder(): Promise<{ id: string; name: string } | null> {
    const doc = await this.picker((google) => {
      const view = new google.picker.DocsView(google.picker.ViewId.FOLDERS)
        .setIncludeFolders(true)
        .setSelectFolderEnabled(true)
        .setMimeTypes("application/vnd.google-apps.folder");
      return new google.picker.PickerBuilder().addView(view).setTitle("Save the show in…");
    });
    return doc ? { id: doc.id, name: doc.name } : null;
  }

  async read(id: string): Promise<string> {
    const response = await this.call(`${DRIVE}/files/${encodeURIComponent(id)}?alt=media`);
    return response.text();
  }

  async update(id: string, text: string, mimeType: string): Promise<void> {
    await this.call(`${UPLOAD}/files/${encodeURIComponent(id)}?uploadType=media`, {
      method: "PATCH",
      headers: { "Content-Type": mimeType },
      body: text,
    });
  }

  async create(name: string, text: string, mimeType: string, folderId?: string): Promise<DriveFile> {
    const boundary = `cute-${crypto.randomUUID()}`;
    const metadata = { name, mimeType, ...(folderId ? { parents: [folderId] } : {}) };
    const body =
      `--${boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${JSON.stringify(metadata)}\r\n` +
      `--${boundary}\r\nContent-Type: ${mimeType}\r\n\r\n${text}\r\n--${boundary}--`;
    const response = await this.call(`${UPLOAD}/files?uploadType=multipart&fields=id,name,parents`, {
      method: "POST",
      headers: { "Content-Type": `multipart/related; boundary=${boundary}` },
      body,
    });
    const file = await response.json();
    return { id: file.id, name: file.name, parent: file.parents?.[0] };
  }
}

export function mimeTypeFor(name: string): string {
  return /\.json$/i.test(name) ? "application/json" : "application/x-yaml";
}
