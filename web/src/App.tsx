import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, formatFor, inBrowser, type Format } from "./api";
import { ContextMenu, type MenuItem } from "./components/ContextMenu";
import { MenuBar, type Menu } from "./components/MenuBar";
import { SidePane, useSidePane } from "./components/SidePane";
import { CueListView } from "./components/CueList";
import { RigEditor } from "./components/RigEditor";
import type { Rig } from "./lighting";
import { ExportDialog } from "./components/ExportDialog";
import { ObjectForm, type CueOption } from "./components/ObjectForm";
import { Drive, isMediaKind, mimeTypeFor, type DriveFile, type MediaKind } from "./drive";
import { chooseFile, download, fileNameFor } from "./files";
import { cueSchema, fieldsOf } from "./schema";
import {
  CUE_TYPES,
  cueLabel,
  availableMoves,
  cueLabels,
  defaultTarget,
  editable,
  findPath,
  getAt,
  groupCue,
  indent,
  insertAfter,
  moveBy,
  moveTo,
  newCue,
  newCueList,
  newShow,
  outdent,
  removeAt,
  setField,
  ungroup,
  updateAt,
  walk,
} from "./tree";
import { suggestNumber } from "./numbering";
import { MediaPicker } from "./components/MediaPicker";
import { IssueLine } from "./components/IssueLine";
import {
  chooseMediaFolder,
  cuePath,
  DEFAULT_MEDIA_DIR,
  displayName,
  fileStatus,
  forgetFolder,
  kindsFor,
  normalizeDir,
  pathInFolder,
  reconnect,
  rememberedFolder,
  type DirHandle,
  type MediaFolder,
} from "./media";
import type { ApiIssue, CheckResult, Cue, GoogleConfig, JsonSchema, Show } from "./types";

const AUTO_NUMBER_KEY = "cute.autoNumber";

type Source = { kind: "local"; name: string } | { kind: "drive"; id: string; name: string; parent?: string };
type Panel = { kind: "cue" } | { kind: "list" } | { kind: "show" } | { kind: "rig" };

/** Opens a page (e.g. the privacy policy) in a new tab, leaving the editor open. */
const openPage = (url: string) => window.open(url, "_blank", "noopener");

export function App() {
  const [schema, setSchema] = useState<JsonSchema | null>(null);
  const [google, setGoogle] = useState<GoogleConfig | null>(null);
  const [show, setShow] = useState<Show>(newShow);
  const [listIndex, setListIndex] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [panel, setPanelState] = useState<Panel>({ kind: "cue" });
  const side = useSidePane();
  /** Show something in the side pane; asking for settings or the rig also brings a collapsed pane back. */
  const setPanel = (p: Panel) => {
    setPanelState(p);
    if (p.kind !== "cue" && side.collapsed) side.setCollapsed(false);
  };
  const [source, setSource] = useState<Source | null>(null);
  const [dirty, setDirty] = useState(false);
  const [check, setCheck] = useState<CheckResult | null>(null);
  const [message, setMessage] = useState<{ text: string; error?: boolean } | null>(null);
  const [exporting, setExporting] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const [mediaFolder, setMediaFolder] = useState<MediaFolder | null>(null);
  const [remembered, setRemembered] = useState<DirHandle | null>(null);
  const [picking, setPicking] = useState(false);
  const [autoNumber, setAutoNumber] = useState(() => localStorage.getItem(AUTO_NUMBER_KEY) !== "off");
  const drive = useRef<Drive | null>(null);

  useEffect(() => localStorage.setItem(AUTO_NUMBER_KEY, autoNumber ? "on" : "off"), [autoNumber]);

  useEffect(() => {
    if (inBrowser) setMessage({ text: "Starting up: loading Python in the browser (about 10 MB the first time)…" });
    api.schema().then(
      (s) => {
        setSchema(s);
        if (inBrowser) setMessage(null);
      },
      (e) =>
        setMessage({
          text: inBrowser ? `Couldn't start Python in the browser: ${e.message}` : `Can't reach the server: ${e.message}`,
          error: true,
        }),
    );
    api.config().then((c) => {
      setGoogle(c.google);
      if (c.google) drive.current = new Drive(c.google);
    });
  }, []);

  // Check the show on the server shortly after each change.
  useEffect(() => {
    const timer = setTimeout(() => {
      api.check(show).then(setCheck, () => setCheck(null));
    }, 350);
    return () => clearTimeout(timer);
  }, [show]);

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty) e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const flash = (text: string, error = false) => setMessage({ text, error });

  const edit = useCallback((fn: (show: Show) => Show) => {
    setShow((s) => fn(s));
    setDirty(true);
  }, []);

  const list = show.cue_lists[Math.min(listIndex, show.cue_lists.length - 1)];
  const cues = list?.cues ?? [];
  const rig: Rig = (show.rig as Rig | undefined) ?? {};

  const editCues = (fn: (cues: Cue[]) => Cue[]) =>
    edit((s) => ({
      ...s,
      cue_lists: s.cue_lists.map((l, i) => (i === listIndex ? { ...l, cues: fn(l.cues) } : l)),
    }));

  const selectedPath = selectedId ? findPath(cues, selectedId) : null;
  const selected = selectedPath ? getAt(cues, selectedPath) : null;

  // --- issues

  const errors = check?.errors ?? [];
  const warnings = check?.warnings ?? [];
  const errorIds = useMemo(() => new Set(errors.map((e) => e.cue_id).filter(Boolean) as string[]), [errors]);
  const warningIds = useMemo(() => new Set(warnings.map((e) => e.cue_id).filter(Boolean) as string[]), [warnings]);

  const labels = useMemo(() => cueLabels(show), [show]);
  const moves = useMemo(() => availableMoves(cues, selectedId), [cues, selectedId]);
  const cueOptions: CueOption[] = useMemo(
    () => [...labels].filter(([id]) => id !== selectedId).map(([id, label]) => ({ id, label })),
    [labels, selectedId],
  );

  const goToIssue = (issue: ApiIssue) => {
    if (issue.cue_id) {
      const index = show.cue_lists.findIndex((l) => findPath(l.cues, issue.cue_id!));
      if (index >= 0) {
        setListIndex(index);
        setSelectedId(issue.cue_id);
        setPanel({ kind: "cue" });
      }
    } else if (issue.path[0] === "cue_lists" && typeof issue.path[1] === "number") {
      setListIndex(issue.path[1]);
      setPanel({ kind: "list" });
    } else {
      setPanel({ kind: "show" });
    }
  };

  // --- cue operations

  /** Change this list's cues, then number the new cue `id` if numbering is on. */
  const editAndNumber = (fn: (cues: Cue[]) => Cue[], id: string) =>
    edit((s) => {
      const added = {
        ...s,
        cue_lists: s.cue_lists.map((l, i) => (i === listIndex ? { ...l, cues: fn(l.cues) } : l)),
      };
      const number = autoNumber ? suggestNumber(added, listIndex, id) : undefined;
      const path = findPath(added.cue_lists[listIndex].cues, id);
      if (!number || !path) return added;
      return {
        ...added,
        cue_lists: added.cue_lists.map((l, i) =>
          i === listIndex ? { ...l, cues: updateAt(l.cues, path, (c) => ({ ...c, number })) } : l,
        ),
      };
    });

  const addCue = (type: string) => {
    const cue = newCue(type);
    const target = defaultTarget(type, selected);
    if (target) cue.target = target;
    editAndNumber((c) => insertAfter(c, selectedId, cue), cue.id);
    setSelectedId(cue.id);
    setPanel({ kind: "cue" });
  };
  const deleteCue = (id = selectedId) => {
    if (!id) return;
    editCues((c) => {
      const path = findPath(c, id);
      return path ? removeAt(c, path) : c;
    });
    if (id === selectedId) setSelectedId(null);
  };
  /** Put a cue in a new group, in its place. */
  const groupIt = (id: string) => {
    const group = newCue("group");
    editAndNumber((c) => groupCue(c, id, group), group.id);
    setSelectedId(group.id);
    setPanel({ kind: "cue" });
  };
  const ungroupIt = (id: string) => {
    const group = findPath(cues, id) ? getAt(cues, findPath(cues, id)!) : null;
    editCues((c) => ungroup(c, id));
    setSelectedId(group?.cues?.[0]?.id ?? null);
  };

  const [menu, setMenu] = useState<{ id: string; x: number; y: number } | null>(null);
  const closeMenu = useCallback(() => setMenu(null), []);
  const menuItems = (id: string): MenuItem[] => {
    const path = findPath(cues, id);
    const cue = path ? getAt(cues, path) : null;
    const can = availableMoves(cues, id);
    return [
      { label: "Group", onSelect: () => groupIt(id) },
      ...(cue?.type === "group"
        ? [{ label: "Ungroup", onSelect: () => ungroupIt(id) }]
        : []),
      { label: "Into group above", onSelect: () => editCues((c) => indent(c, id)), disabled: !can.indent },
      { label: "Out of group", onSelect: () => editCues((c) => outdent(c, id)), disabled: !can.outdent },
      { label: "Move up", onSelect: () => editCues((c) => moveBy(c, id, -1)), disabled: !can.up, separator: true },
      { label: "Move down", onSelect: () => editCues((c) => moveBy(c, id, 1)), disabled: !can.down },
      { label: "Delete", onSelect: () => deleteCue(id), danger: true, separator: true },
    ];
  };
  const changeCue = (key: string, value: unknown) => {
    if (!selectedPath) return;
    if (key === "id" && typeof value === "string" && value) setSelectedId(value);
    editCues((c) => updateAt(c, selectedPath, (cue) => setField(cue, key, value)));
  };

  // --- files

  const open = (text: string, format: Format, from: Source) =>
    api.parse(text, format).then((result) => {
      const data = result.show ?? result.data;
      if (!data) {
        flash(result.errors.map((e) => e.message).join("; "), true);
        return;
      }
      setShow(editable(data));
      setListIndex(0);
      setSelectedId(null);
      setPanel({ kind: "cue" });
      setSource(from);
      setDirty(false);
      flash(result.ok ? `Opened ${from.name}` : `Opened ${from.name}, which has problems: see below`, !result.ok);
    });

  const confirmDiscard = () => !dirty || window.confirm("Discard unsaved changes?");

  const newFile = () => {
    if (!confirmDiscard()) return;
    setShow(newShow());
    setSource(null);
    setSelectedId(null);
    setListIndex(0);
    setDirty(false);
  };

  const openLocal = async () => {
    if (!confirmDiscard()) return;
    const file = await chooseFile(".yaml,.yml,.json");
    if (file) await open(await file.text(), formatFor(file.name), { kind: "local", name: file.name });
  };

  const downloadFile = async (format: Format) => {
    const { text } = await api.format(show, format);
    // Named after the show's title, so renaming the show renames the download.
    // Untitled: keep the name of the file it came from, if it's the same format.
    const name =
      !show.title?.trim() && source?.kind === "local" && formatFor(source.name) === format
        ? source.name
        : fileNameFor(show.title, format);
    download(name, text, format === "json" ? "application/json" : "application/x-yaml");
    if (source?.kind !== "drive") {
      setSource({ kind: "local", name });
      setDirty(false);
    }
  };

  const withDrive = async (fn: (d: Drive) => Promise<void>) => {
    if (!drive.current) return;
    try {
      await fn(drive.current);
      setSignedIn(drive.current.signedIn);
    } catch (e) {
      setSignedIn(drive.current.signedIn);
      flash(e instanceof Error ? e.message : String(e), true);
    }
  };

  const pickMediaFromDrive = async (kind: MediaKind) => {
    let picked = null as DriveFile | null;
    await withDrive(async (d) => {
      picked = await d.pickMedia(kind);
    });
    return picked;
  };

  const openDrive = () =>
    withDrive(async (d) => {
      if (!confirmDiscard()) return;
      const file = await d.pickFile();
      if (!file) return;
      const text = await d.read(file.id);
      await open(text, formatFor(file.name), { kind: "drive", ...file });
    });

  const saveDriveAs = () =>
    withDrive(async (d) => {
      const folder = await d.pickFolder();
      if (!folder) return;
      const name = fileNameFor(show.title, "yaml");
      const { text } = await api.format(show, "yaml");
      const file = await d.create(name, text, mimeTypeFor(name), folder.id);
      setSource({ kind: "drive", ...file });
      setDirty(false);
      flash(`Saved ${file.name} in ${folder.name}`);
    });

  const save = () => {
    if (source?.kind !== "drive") {
      if (google) saveDriveAs();
      else downloadFile("yaml");
      return;
    }
    withDrive(async (d) => {
      const format = formatFor(source.name);
      const { text } = await api.format(show, format);
      await d.update(source.id, text, mimeTypeFor(source.name));
      setDirty(false);
      flash(`Saved ${source.name} to Google Drive`);
    });
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "s") {
        e.preventDefault();
        save();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  // --- lists

  const addList = () => {
    edit((s) => ({ ...s, cue_lists: [...s.cue_lists, newCueList(`List ${s.cue_lists.length + 1}`)] }));
    setListIndex(show.cue_lists.length);
    setSelectedId(null);
    setPanel({ kind: "list" });
  };
  const removeList = () => {
    if (show.cue_lists.length <= 1 || !window.confirm(`Delete the list "${list.name || list.id}" and its cues?`)) return;
    edit((s) => ({ ...s, cue_lists: s.cue_lists.filter((_, i) => i !== listIndex) }));
    setListIndex(0);
    setSelectedId(null);
    setPanel({ kind: "cue" });
  };

  // --- media folder on this computer

  const mediaDir = typeof show.media_dir === "string" ? show.media_dir : undefined;
  const mediaPaths = useMemo(() => new Set(mediaFolder?.files.map((f) => f.path)), [mediaFolder]);
  const missingIds = useMemo(() => {
    const ids = new Set<string>();
    if (!mediaFolder) return ids;
    for (const cue of walk(cues)) {
      if (typeof cue.file === "string" && fileStatus(mediaFolder, mediaPaths, mediaDir, cue.file) === "missing") {
        ids.add(cue.id);
      }
    }
    return ids;
  }, [mediaFolder, mediaPaths, mediaDir, cues]);

  useEffect(() => {
    rememberedFolder().then((handle) => handle && setRemembered(handle));
  }, []);

  const linkFolder = async (): Promise<MediaFolder | null> => {
    let folder: MediaFolder | null;
    try {
      folder = await chooseMediaFolder();
    } catch (e) {
      flash(`Couldn't open the folder: ${e instanceof Error ? e.message : e}`, true);
      return null;
    }
    if (!folder) return null;
    setMediaFolder(folder);
    if (folder.handle) setRemembered(folder.handle);
    const count = `${folder.files.length} file${folder.files.length === 1 ? "" : "s"}`;
    if (mediaDir === undefined && folder.name !== DEFAULT_MEDIA_DIR) {
      // The show hasn't said where its media is: assume this folder sits next to the show file.
      edit((s) => (s.media_dir === undefined ? { ...s, media_dir: folder.name } : s));
      flash(
        `Linked “${folder.name}” (${count}). Cue files will be “${folder.name}/…”, relative to the show file; ` +
          "if the folder is somewhere else, change the media folder in Show settings.",
      );
    } else {
      flash(`Linked “${folder.name}” (${count}) as the show's media folder “${normalizeDir(mediaDir) || "."}”.`);
    }
    return folder;
  };

  const reconnectFolder = async (): Promise<MediaFolder | null> => {
    if (!remembered) return linkFolder();
    try {
      const folder = await reconnect(remembered);
      if (folder) setMediaFolder(folder);
      else flash(`The browser didn't allow access to “${remembered.name}”.`, true);
      return folder;
    } catch (e) {
      flash(`Couldn't reopen “${remembered.name}”: ${e instanceof Error ? e.message : e}`, true);
      return null;
    }
  };

  const forgetMediaFolder = () => {
    setMediaFolder(null);
    setRemembered(null);
    forgetFolder();
  };

  const browse = async () => {
    if (!mediaFolder && !(remembered ? await reconnectFolder() : await linkFolder())) return;
    setPicking(true);
  };

  const pickFile = (path: string) => {
    if (!selectedPath || !selected) return;
    const file = cuePath(mediaDir, path);
    editCues((c) =>
      updateAt(c, selectedPath, (cue) => ({ ...cue, file, ...(cue.name ? {} : { name: displayName(path) }) })),
    );
    setPicking(false);
  };

  // --- inspector

  const inspector = () => {
    if (!schema) return <div className="empty">Loading…</div>;
    if (panel.kind === "rig") {
      return (
        <>
          <h2>Rig</h2>
          <RigEditor
            rig={rig}
            issues={errors.filter((e) => e.path[0] === "rig")}
            onChange={(next) => edit((s) => ({ ...s, rig: next }))}
          />
        </>
      );
    }
    if (panel.kind === "show") {
      return (
        <>
          <h2>Show</h2>
          <MediaFolderSection
            folder={mediaFolder}
            remembered={remembered}
            mediaDir={normalizeDir(mediaDir)}
            onLink={linkFolder}
            onReconnect={reconnectFolder}
            onForget={forgetMediaFolder}
          />
          <ObjectForm
            fields={fieldsOf(schema, schema, ["cute", "cue_lists", "rig"])}
            value={show}
            issues={errors
              .filter((e) => !e.cue_id && e.path[0] !== "cue_lists" && e.path[0] !== "rig")
              .map((e) => ({ ...e, field: String(e.path[0]) }))}
            onChange={(key, value) => edit((s) => setField(s, key, value))}
          />
        </>
      );
    }
    if (panel.kind === "list") {
      return (
        <>
          <h2>Cue list</h2>
          <ObjectForm
            fields={fieldsOf(schema.$defs.CueList, schema, ["cues"])}
            value={list}
            onChange={(key, value) =>
              edit((s) => ({
                ...s,
                cue_lists: s.cue_lists.map((l, i) => (i === listIndex ? setField(l, key, value) : l)),
              }))
            }
          />
          <button className="danger" onClick={removeList} disabled={show.cue_lists.length <= 1}>
            Delete this list
          </button>
        </>
      );
    }
    if (!selected) return <div className="empty">Select a cue to edit it.</div>;
    const model = cueSchema(schema, selected.type);
    if (!model) return <div className="empty">Unknown cue type “{selected.type}”.</div>;
    const cueIssues = errors.filter((e) => e.cue_id === selected.id);
    const cueWarnings = warnings.filter((e) => e.cue_id === selected.id);
    const known = new Set(Object.keys(model.properties));
    const kind = selected.type;
    return (
      <>
        <h2>
          <span className={`badge type-${selected.type}`}>{selected.type}</span> {cueLabel(selected)}
        </h2>
        {model.description && <p className="muted description">{model.description.split("\n")[0]}</p>}
        <IssueList issues={[...cueIssues.filter((i) => !i.field || !known.has(i.field)), ...cueWarnings]} />
        <ObjectForm
          fields={fieldsOf(model, schema)}
          value={selected}
          issues={cueIssues}
          cueOptions={cueOptions}
          onChange={changeCue}
          lighting={{ rig, editRig: () => setPanel({ kind: "rig" }) }}
          media={{
            browse,
            status: (file) => (mediaFolder ? fileStatus(mediaFolder, mediaPaths, mediaDir, file) : null),
            folderName: mediaFolder?.name,
            mediaDir: normalizeDir(mediaDir),
            pickFromDrive: google && isMediaKind(kind) ? () => pickMediaFromDrive(kind) : undefined,
          }}
        />
      </>
    );
  };

  const otherIssues = [...errors, ...warnings];

  const linkMedia = () => (mediaFolder ? setPanel({ kind: "show" }) : remembered ? reconnectFolder() : linkFolder());
  const menus: Menu[] = [
    {
      label: "File",
      items: [
        { label: "New", onSelect: newFile },
        { label: "Open file…", onSelect: openLocal },
        ...(google ? [{ label: "Open from Drive…", onSelect: openDrive }] : []),
        {
          label: "Save",
          onSelect: save,
          shortcut: "Ctrl+S",
          separator: true,
          disabled: source?.kind === "drive" && !dirty,
        },
        ...(google ? [{ label: "Save to Drive…", onSelect: saveDriveAs }] : []),
        { label: "Download YAML", onSelect: () => downloadFile("yaml") },
        { label: "Download JSON", onSelect: () => downloadFile("json") },
        { label: "Export…", onSelect: () => setExporting(true), separator: true },
      ],
    },
    {
      label: "Edit",
      items: selectedId
        ? menuItems(selectedId)
        : [{ label: "Select a cue to edit it", onSelect: () => {}, disabled: true }],
    },
    {
      label: "Show",
      items: [
        { label: "Show settings", onSelect: () => setPanel({ kind: "show" }) },
        { label: "Rig…", onSelect: () => setPanel({ kind: "rig" }) },
        {
          label: mediaFolder ? "Media folder settings" : remembered ? `Reconnect media folder ${remembered.name}` : "Link media folder…",
          onSelect: linkMedia,
        },
        { label: "New cue list", onSelect: addList, separator: true },
        { label: "Cue list settings", onSelect: () => setPanel({ kind: "list" }) },
        { label: "Delete this list", onSelect: removeList, disabled: show.cue_lists.length <= 1, danger: true },
      ],
    },
    {
      label: "Help",
      items: [
        { label: "Source code on GitHub", onSelect: () => openPage("https://github.com/will-snavely/cute") },
        { label: "Privacy policy", onSelect: () => openPage("privacy.html"), separator: true },
        { label: "Terms of service", onSelect: () => openPage("terms.html") },
      ],
    },
  ];

  return (
    <div className="app">
      <header className="topbar">
        <h1>
          <img className="logo" src={`${import.meta.env.BASE_URL}logo-64.png`} alt="" />
          cute
        </h1>
        <MenuBar menus={menus} />
        <input
          className="title"
          value={show.title ?? ""}
          placeholder="Show title"
          onChange={(e) => edit((s) => setField(s, "title", e.target.value))}
          aria-label="Show title"
        />
        <span className="file-status">
          {source ? (source.kind === "drive" ? `Drive: ${source.name}` : source.name) : "not saved"}
          {dirty && <span className="dirty" title="Unsaved changes"> ●</span>}
        </span>
        <div className="topbar-right">
          {source?.kind === "drive" && dirty && (
            <button className="primary" onClick={save} title="Save to Google Drive (Ctrl+S)">
              Save
            </button>
          )}
          {google &&
            (signedIn ? (
              <button
                className="account"
                title="Signed in to Google Drive. Click to sign out."
                onClick={() => {
                  drive.current?.signOut();
                  setSignedIn(false);
                }}
              >
                Drive ✓ · Sign out
              </button>
            ) : (
              <button className="account" onClick={() => withDrive((d) => d.signIn())}>
                Sign in with Google
              </button>
            ))}
        </div>
      </header>

      {message && (
        <div className={`message ${message.error ? "error" : ""}`} onClick={() => setMessage(null)}>
          {message.text}
        </div>
      )}

      <main className="workspace">
        <section className="list-pane">
          <div className="tabs" role="tablist">
            {show.cue_lists.map((l, i) => (
              <button
                key={l.id}
                role="tab"
                aria-selected={i === listIndex}
                className={`list-tab${i === listIndex ? " active" : ""}`}
                onClick={() => {
                  if (i === listIndex) setPanel({ kind: "list" });
                  else {
                    setListIndex(i);
                    setSelectedId(null);
                  }
                }}
                title="Click again for the list's settings"
              >
                {l.name || "(untitled list)"}
              </button>
            ))}
            <button className="add-tab" onClick={addList} title="Add a cue list">
              +
            </button>
            <button
              className="media-chip"
              onClick={linkMedia}
              title={
                mediaFolder
                  ? `Linked to the show's media folder “${normalizeDir(mediaDir) || "."}”. Click for settings.`
                  : "Link the folder on this computer that holds the show's media"
              }
            >
              {mediaFolder
                ? `Media: ${mediaFolder.name} (${mediaFolder.files.length})`
                : remembered
                  ? `Reconnect media: ${remembered.name}`
                  : "Link media folder…"}
            </button>
            <button
              className={`rig-button ${panel.kind === "rig" ? "active" : ""}`}
              onClick={() => setPanel({ kind: "rig" })}
              title="Fixtures, groups and the DMX patch"
            >
              Rig{rig.fixtures?.length ? ` (${rig.fixtures.length})` : ""}
            </button>
            <button className={`show-settings ${panel.kind === "show" ? "active" : ""}`} onClick={() => setPanel({ kind: "show" })}>
              Show settings
            </button>
          </div>
          <div className="toolbar">
            <span className="label">Add</span>
            {CUE_TYPES.map((t) => (
              <button key={t} className={`add type-${t}`} onClick={() => addCue(t)}>
                {t}
              </button>
            ))}
            <label className="auto-number" title="Give new cues a number from the cues around them">
              <input type="checkbox" checked={autoNumber} onChange={(e) => setAutoNumber(e.target.checked)} /> Number
              new cues
            </label>
          </div>
          <div className="toolbar selection-bar" role="toolbar" aria-label="Selected cue">
            <span className="label selection-name" title={selectedId ? labels.get(selectedId) : undefined}>
              {selectedId ? `Selected: ${labels.get(selectedId)}` : "No cue selected"}
            </span>
            <span className="button-group">
              <button onClick={() => selectedId && editCues((c) => moveBy(c, selectedId, -1))} disabled={!moves.up} title="Move up">
                ↑ Up
              </button>
              <button onClick={() => selectedId && editCues((c) => moveBy(c, selectedId, 1))} disabled={!moves.down} title="Move down">
                ↓ Down
              </button>
            </span>
            <span className="button-group">
              <button
                onClick={() => selectedId && editCues((c) => indent(c, selectedId))}
                disabled={!moves.indent}
                title="Move into the group just above (or drag it onto a group)"
              >
                → Into group above
              </button>
              <button
                onClick={() => selectedId && editCues((c) => outdent(c, selectedId))}
                disabled={!moves.outdent}
                title="Move out of its group, to just after the group"
              >
                ← Out of group
              </button>
            </span>
            <span className="spacer" />
            <button className="danger" onClick={() => deleteCue()} disabled={!selected} title="Delete the selected cue">
              Delete
            </button>
          </div>
          <div className="list-scroll">
            <CueListView
              cues={cues}
              selectedId={selectedId}
              onSelect={(id) => {
                setSelectedId(id);
                setPanel({ kind: "cue" });
              }}
              errorIds={errorIds}
              warningIds={warningIds}
              missingIds={missingIds}
              labels={labels}
              onMove={(id, targetId, position) => editCues((c) => moveTo(c, id, targetId, position))}
              onContextMenu={(id, x, y) => {
                setPanel({ kind: "cue" });
                setMenu({ id, x, y });
              }}
            />
            {menu && findPath(cues, menu.id) && (
              <ContextMenu
                x={menu.x}
                y={menu.y}
                label={`Cue ${labels.get(menu.id) ?? ""}`}
                items={menuItems(menu.id)}
                onClose={closeMenu}
              />
            )}
          </div>
          <footer className="problems">
            {check === null ? (
              <span className="muted">Checking…</span>
            ) : otherIssues.length === 0 ? (
              <span className="ok">✓ No problems</span>
            ) : (
              <details open={errors.length > 0}>
                <summary>
                  {errors.length} problem{errors.length === 1 ? "" : "s"}, {warnings.length} warning
                  {warnings.length === 1 ? "" : "s"}
                </summary>
                <ul>
                  {otherIssues.map((issue, i) => (
                    <li key={i} className={i < errors.length ? "error" : "warning"}>
                      <IssueLine issue={issue} labels={labels} onGoTo={goToIssue} />
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </footer>
        </section>
        <SidePane
          width={side.width}
          collapsed={side.collapsed}
          onWidth={side.setWidth}
          onCollapsed={side.setCollapsed}
        >
          {inspector()}
        </SidePane>
      </main>

      {exporting && (
        <ExportDialog
          show={show}
          labels={labels}
          onGoTo={(issue) => {
            setExporting(false);
            goToIssue(issue);
          }}
          onClose={() => setExporting(false)}
        />
      )}
      {picking && mediaFolder && selected && (
        <MediaPicker
          folder={mediaFolder}
          kinds={kindsFor(selected.type)}
          current={typeof selected.file === "string" ? pathInFolder(mediaDir, selected.file) : null}
          onPick={pickFile}
          onChangeFolder={() => linkFolder()}
          onClose={() => setPicking(false)}
        />
      )}
    </div>
  );
}

function MediaFolderSection({
  folder,
  remembered,
  mediaDir,
  onLink,
  onReconnect,
  onForget,
}: {
  folder: MediaFolder | null;
  remembered: DirHandle | null;
  mediaDir: string;
  onLink: () => void;
  onReconnect: () => void;
  onForget: () => void;
}) {
  return (
    <section className="media-folder">
      <h3>Media folder on this computer</h3>
      {folder ? (
        <p>
          <strong>{folder.name}</strong> · {folder.files.length} file{folder.files.length === 1 ? "" : "s"}
          <br />
          <span className="muted">
            Linked to the show's media folder <code>{mediaDir || "."}</code>: a file you pick from it is saved as{" "}
            <code>{mediaDir ? `${mediaDir}/` : ""}…</code>, relative to the show file.
          </span>
        </p>
      ) : (
        <p className="muted">
          Link the folder that holds this show's media to pick cue files from it. The browser only reads the file
          names; nothing is uploaded.
        </p>
      )}
      <div className="actions">
        {!folder && remembered && <button onClick={onReconnect}>Reconnect “{remembered.name}”</button>}
        <button onClick={onLink}>{folder || remembered ? "Choose another folder…" : "Link media folder…"}</button>
        {(folder || remembered) && (
          <button className="danger" onClick={onForget}>
            Forget
          </button>
        )}
      </div>
    </section>
  );
}

function IssueList({ issues }: { issues: ApiIssue[] }) {
  if (issues.length === 0) return null;
  return (
    <ul className="cue-issues">
      {issues.map((issue, i) => (
        <li key={i}>{issue.message}</li>
      ))}
    </ul>
  );
}
