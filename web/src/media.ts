// A media folder on this computer, linked to the show's `media_dir`.
//
// The browser never uploads anything: it only lists file names (and can read
// a file later, e.g. for its channel count). Cue paths are relative to the
// show file, so a file at <folder>/sfx/rain.wav becomes "<media_dir>/sfx/rain.wav".
//
// Chrome and Edge give a folder handle (File System Access API) that can be
// remembered and reconnected next visit; other browsers use a folder
// <input>, chosen again each session.

export const DEFAULT_MEDIA_DIR = "media";
const MAX_FILES = 20_000;

export interface MediaFile {
  /** Path inside the media folder, with "/" separators: "sfx/rain.wav". */
  path: string;
  size: number;
  getFile: () => Promise<File>;
}

export interface MediaFolder {
  name: string;
  files: MediaFile[];
  /** Present when the browser can remember the folder (File System Access API). */
  handle?: DirHandle;
  truncated: boolean;
}

// Just the parts of the File System Access API we use (not in every TS DOM lib).
export interface FileHandle {
  kind: "file";
  name: string;
  getFile(): Promise<File>;
}
export interface DirHandle {
  kind: "directory";
  name: string;
  entries(): AsyncIterable<[string, FileHandle | DirHandle]>;
  queryPermission?(options: { mode: "read" }): Promise<PermissionState>;
  requestPermission?(options: { mode: "read" }): Promise<PermissionState>;
}
declare global {
  interface Window {
    showDirectoryPicker?: (options?: { id?: string; mode?: "read" }) => Promise<DirHandle>;
  }
}

// --- kinds of media --------------------------------------------------------

export type MediaKind = "audio" | "video" | "image";

const EXTENSIONS: Record<MediaKind, string[]> = {
  audio: ["wav", "aif", "aiff", "aifc", "mp3", "m4a", "aac", "flac", "ogg", "oga", "opus", "caf", "w64", "rf64"],
  video: ["mov", "mp4", "m4v", "avi", "mkv", "webm", "mpg", "mpeg", "mxf", "hap"],
  image: ["png", "jpg", "jpeg", "gif", "tif", "tiff", "bmp", "webp", "heic", "psd", "svg"],
};

export function kindOf(path: string): MediaKind | null {
  const ext = path.split(".").pop()?.toLowerCase() ?? "";
  for (const [kind, exts] of Object.entries(EXTENSIONS) as [MediaKind, string[]][]) {
    if (exts.includes(ext)) return kind;
  }
  return null;
}

/** The kinds of file a cue type plays (video cues can also play audio-only files in QLab, but don't suggest them). */
export function kindsFor(cueType: string): MediaKind[] | null {
  if (cueType === "audio") return ["audio"];
  if (cueType === "video") return ["video"];
  if (cueType === "image") return ["image"];
  return null;
}

// --- paths ------------------------------------------------------------------

/** "./media/" → "media"; "." or "" → "" (the show folder itself). */
export function normalizeDir(dir: string | undefined): string {
  let d = (dir ?? DEFAULT_MEDIA_DIR).trim().replace(/\\/g, "/");
  while (d.startsWith("./")) d = d.slice(2);
  d = d.replace(/\/+$/, "");
  return d === "." ? "" : d;
}

/** The cue's `file` for a file in the media folder. */
export function cuePath(mediaDir: string | undefined, path: string): string {
  const dir = normalizeDir(mediaDir);
  return dir ? `${dir}/${path}` : path;
}

/** The path inside the media folder for a cue's `file`, or null if it isn't under media_dir. */
export function pathInFolder(mediaDir: string | undefined, file: string): string | null {
  const dir = normalizeDir(mediaDir);
  let f = file.trim().replace(/\\/g, "/");
  while (f.startsWith("./")) f = f.slice(2);
  if (!dir) return f.startsWith("../") || f.startsWith("/") ? null : f;
  return f.startsWith(`${dir}/`) ? f.slice(dir.length + 1) : null;
}

export type FileStatus = "found" | "missing" | "outside";

/** Whether a cue's file is in the linked folder. */
export function fileStatus(folder: MediaFolder, paths: ReadonlySet<string>, mediaDir: string | undefined, file: string): FileStatus {
  const inside = pathInFolder(mediaDir, file);
  if (inside === null) return "outside";
  if (paths.has(inside)) return "found";
  return folder.truncated ? "found" : "missing"; // can't tell in a huge folder
}

/** A file name without its folder and extension, for a cue name: "sfx/Rain 2.wav" → "Rain 2". */
export function displayName(path: string): string {
  const base = path.split("/").pop() ?? path;
  const dot = base.lastIndexOf(".");
  return dot > 0 ? base.slice(0, dot) : base;
}

// --- reading folders --------------------------------------------------------

const hidden = (name: string) => name.startsWith(".") || name === "Thumbs.db" || name === "desktop.ini";

export async function scanDirectory(handle: DirHandle): Promise<MediaFolder> {
  const files: MediaFile[] = [];
  let truncated = false;
  async function walk(dir: DirHandle, prefix: string): Promise<void> {
    for await (const [name, entry] of dir.entries()) {
      if (hidden(name)) continue;
      if (files.length >= MAX_FILES) {
        truncated = true;
        return;
      }
      if (entry.kind === "directory") await walk(entry, `${prefix}${name}/`);
      else {
        const file = await entry.getFile();
        files.push({ path: `${prefix}${name}`, size: file.size, getFile: () => entry.getFile() });
      }
    }
  }
  await walk(handle, "");
  files.sort((a, b) => a.path.localeCompare(b.path, undefined, { numeric: true }));
  return { name: handle.name, files, handle, truncated };
}

/** From a folder <input>'s files, whose webkitRelativePath is "<folder>/<path>". */
export function fromFileList(list: ArrayLike<File>): MediaFolder | null {
  const all = Array.from(list);
  if (all.length === 0) return null;
  const name = (all[0].webkitRelativePath || all[0].name).split("/")[0];
  const files = all
    .map((file) => ({ file, path: (file.webkitRelativePath || file.name).split("/").slice(1).join("/") }))
    .filter(({ path }) => path && !path.split("/").some(hidden))
    .slice(0, MAX_FILES)
    .map(({ file, path }) => ({ path, size: file.size, getFile: async () => file }));
  files.sort((a, b) => a.path.localeCompare(b.path, undefined, { numeric: true }));
  return { name, files, truncated: all.length > MAX_FILES };
}

function chooseWithInput(): Promise<MediaFolder | null> {
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.webkitdirectory = true;
    input.multiple = true;
    input.onchange = () => resolve(input.files ? fromFileList(input.files) : null);
    input.oncancel = () => resolve(null);
    input.click();
  });
}

/** Ask the user for their media folder. Null if they cancel. */
export async function chooseMediaFolder(): Promise<MediaFolder | null> {
  if (window.showDirectoryPicker) {
    let handle: DirHandle;
    try {
      handle = await window.showDirectoryPicker({ id: "cute-media", mode: "read" });
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") return null;
      throw e;
    }
    await rememberFolder(handle);
    return scanDirectory(handle);
  }
  return chooseWithInput();
}

// --- remembering the folder (Chrome, Edge) ------------------------------------

const DB = "cute";
const STORE = "handles";
const KEY = "media-folder";

function openDb(): Promise<IDBDatabase> | null {
  if (typeof indexedDB === "undefined") return null;
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function withStore<T>(mode: IDBTransactionMode, fn: (store: IDBObjectStore) => IDBRequest<T>): Promise<T | undefined> {
  try {
    const db = await openDb();
    if (!db) return undefined;
    return await new Promise<T>((resolve, reject) => {
      const request = fn(db.transaction(STORE, mode).objectStore(STORE));
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  } catch {
    return undefined; // private browsing etc.: just don't remember
  }
}

export const rememberFolder = (handle: DirHandle) => withStore("readwrite", (s) => s.put(handle, KEY));
export const forgetFolder = () => withStore("readwrite", (s) => s.delete(KEY));
export const rememberedFolder = () => withStore<DirHandle | undefined>("readonly", (s) => s.get(KEY));

/** Reopen a remembered folder. Needs a click (the browser asks again for permission). */
export async function reconnect(handle: DirHandle): Promise<MediaFolder | null> {
  const state = (await handle.queryPermission?.({ mode: "read" })) ?? "granted";
  if (state !== "granted" && (await handle.requestPermission?.({ mode: "read" })) !== "granted") return null;
  return scanDirectory(handle);
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(0)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}
