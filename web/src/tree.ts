// Pure operations on a cue tree. Paths are lists of indices: [2, 0] is the
// first cue inside the third cue (a group).

import type { Cue, CueList, Show } from "./types";

export type Path = number[];

export function newId(): string {
  return crypto.randomUUID();
}

export const CUE_TYPES = [
  "memo",
  "light",
  "audio",
  "video",
  "image",
  "fade",
  "start",
  "stop",
  "pause",
  "script",
  "wait",
  "group",
] as const;

export function newCue(type: string): Cue {
  const cue: Cue = { type, id: newId(), name: "" };
  if (type === "group") cue.cues = [];
  return cue;
}

/** Cue types that act on another cue, and the types they can act on (null: any). */
const TARGETS: { [type: string]: ReadonlySet<string> | null } = {
  start: null,
  stop: null,
  pause: null,
  fade: new Set(["audio", "video", "image", "group"]),
};

/** The target a new cue of `type` should get when `selected` is selected, if any. */
export function defaultTarget(type: string, selected: Cue | null): string | undefined {
  if (!selected || !(type in TARGETS)) return undefined;
  const accepts = TARGETS[type];
  return accepts === null || accepts.has(selected.type) ? selected.id : undefined;
}

export function newCueList(name = "Main"): CueList {
  return { id: newId(), name, cues: [] };
}

export function newShow(): Show {
  return { cute: 1, title: "Untitled show", cue_lists: [newCueList()] };
}

/** Make loose file data editable: every list and cue gets an id, lists get a cues array. */
export function editable(data: { [key: string]: unknown }): Show {
  const fixCues = (cues: unknown): Cue[] =>
    (Array.isArray(cues) ? cues : [])
      .filter((c) => c && typeof c === "object")
      .map((c: Cue) => ({
        ...c,
        id: c.id != null && c.id !== "" ? String(c.id) : newId(),
        ...(c.type === "group" || Array.isArray(c.cues) ? { cues: fixCues(c.cues) } : {}),
      }));
  const lists = Array.isArray(data.cue_lists) ? data.cue_lists : [];
  return {
    ...data,
    cute: 1,
    cue_lists: lists.map((l: CueList) => ({
      ...l,
      id: l.id != null && l.id !== "" ? String(l.id) : newId(),
      cues: fixCues(l.cues),
    })),
  } as Show;
}

export function findPath(cues: Cue[], id: string): Path | null {
  for (let i = 0; i < cues.length; i++) {
    if (cues[i].id === id) return [i];
    const children = cues[i].cues;
    if (children) {
      const sub = findPath(children, id);
      if (sub) return [i, ...sub];
    }
  }
  return null;
}

export function getAt(cues: Cue[], path: Path): Cue {
  let cue = cues[path[0]];
  for (const i of path.slice(1)) cue = cue.cues![i];
  return cue;
}

/** Replace the list of cues at `parent` (a group's path, or [] for the top). */
function updateChildren(cues: Cue[], parent: Path, fn: (children: Cue[]) => Cue[]): Cue[] {
  if (parent.length === 0) return fn(cues);
  const [i, ...rest] = parent;
  const copy = cues.slice();
  copy[i] = { ...copy[i], cues: updateChildren(copy[i].cues ?? [], rest, fn) };
  return copy;
}

export function updateAt(cues: Cue[], path: Path, fn: (cue: Cue) => Cue): Cue[] {
  const index = path[path.length - 1];
  return updateChildren(cues, path.slice(0, -1), (children) => {
    const copy = children.slice();
    copy[index] = fn(copy[index]);
    return copy;
  });
}

export function removeAt(cues: Cue[], path: Path): Cue[] {
  const index = path[path.length - 1];
  return updateChildren(cues, path.slice(0, -1), (children) => children.filter((_, i) => i !== index));
}

export function insertAt(cues: Cue[], path: Path, cue: Cue): Cue[] {
  const index = path[path.length - 1];
  return updateChildren(cues, path.slice(0, -1), (children) => [
    ...children.slice(0, index),
    cue,
    ...children.slice(index),
  ]);
}

/** Add a cue just after the selected one, at the same level, or at the end. */
export function insertAfter(cues: Cue[], selectedId: string | null, cue: Cue): Cue[] {
  const path = selectedId ? findPath(cues, selectedId) : null;
  if (!path) return [...cues, cue];
  const next = [...path.slice(0, -1), path[path.length - 1] + 1];
  return insertAt(cues, next, cue);
}

/** Put a cue inside `group` (which should have no cues), in the cue's place. */
export function groupCue(cues: Cue[], id: string, group: Cue): Cue[] {
  const path = findPath(cues, id);
  if (!path) return cues;
  const cue = getAt(cues, path);
  return updateChildren(cues, path.slice(0, -1), (children) =>
    children.map((c, i) => (i === path[path.length - 1] ? { ...group, cues: [cue] } : c)),
  );
}

/** Replace a group with its cues. */
export function ungroup(cues: Cue[], id: string): Cue[] {
  const path = findPath(cues, id);
  if (!path) return cues;
  const group = getAt(cues, path);
  if (group.type !== "group") return cues;
  const index = path[path.length - 1];
  return updateChildren(cues, path.slice(0, -1), (children) => [
    ...children.slice(0, index),
    ...(group.cues ?? []),
    ...children.slice(index + 1),
  ]);
}

/** Which of moveBy / indent / outdent would change anything for this cue. */
export function availableMoves(cues: Cue[], id: string | null) {
  const none = { up: false, down: false, indent: false, outdent: false };
  const path = id ? findPath(cues, id) : null;
  if (!path) return none;
  const index = path[path.length - 1];
  const parent = path.slice(0, -1);
  const siblings = parent.length ? (getAt(cues, parent).cues ?? []) : cues;
  return {
    up: index > 0,
    down: index < siblings.length - 1,
    indent: index > 0 && siblings[index - 1].type === "group",
    outdent: parent.length > 0,
  };
}

export function moveBy(cues: Cue[], id: string, delta: -1 | 1): Cue[] {
  const path = findPath(cues, id);
  if (!path) return cues;
  const index = path[path.length - 1];
  const parent = path.slice(0, -1);
  return updateChildren(cues, parent, (children) => {
    const to = index + delta;
    if (to < 0 || to >= children.length) return children;
    const copy = children.slice();
    [copy[index], copy[to]] = [copy[to], copy[index]];
    return copy;
  });
}

export type DropPosition = "before" | "after" | "inside";

/**
 * Move a cue next to another one ("before"/"after", at that cue's level), into
 * a group ("inside", at its end), or to the end of the list (target null).
 * Unchanged if the move is impossible: onto itself, or a group into its own contents.
 */
export function moveTo(cues: Cue[], id: string, targetId: string | null, position: DropPosition): Cue[] {
  const from = findPath(cues, id);
  if (!from || targetId === id) return cues;
  const moving = getAt(cues, from);
  if (targetId !== null && moving.cues && findPath(moving.cues, targetId)) return cues;
  const without = removeAt(cues, from);
  if (targetId === null) return [...without, moving];
  const to = findPath(without, targetId);
  if (!to) return cues;
  if (position === "inside") {
    const target = getAt(without, to);
    if (target.type !== "group") return cues;
    return updateAt(without, to, (group) => ({ ...group, cues: [...(group.cues ?? []), moving] }));
  }
  const index = to[to.length - 1] + (position === "after" ? 1 : 0);
  return insertAt(without, [...to.slice(0, -1), index], moving);
}

/** Move a cue into the group just above it. */
export function indent(cues: Cue[], id: string): Cue[] {
  const path = findPath(cues, id);
  if (!path) return cues;
  const index = path[path.length - 1];
  if (index === 0) return cues;
  const prevPath = [...path.slice(0, -1), index - 1];
  const prev = getAt(cues, prevPath);
  if (prev.type !== "group") return cues;
  const cue = getAt(cues, path);
  const without = removeAt(cues, path);
  return updateAt(without, prevPath, (group) => ({ ...group, cues: [...(group.cues ?? []), cue] }));
}

/** Move a cue out of its group, to just after the group. */
export function outdent(cues: Cue[], id: string): Cue[] {
  const path = findPath(cues, id);
  if (!path || path.length < 2) return cues;
  const cue = getAt(cues, path);
  const groupPath = path.slice(0, -1);
  const without = removeAt(cues, path);
  return insertAt(without, [...groupPath.slice(0, -1), groupPath[groupPath.length - 1] + 1], cue);
}

export interface Row {
  cue: Cue;
  depth: number;
  path: Path;
}

export function flatten(cues: Cue[], collapsed: ReadonlySet<string> = new Set(), depth = 0, base: Path = []): Row[] {
  const rows: Row[] = [];
  cues.forEach((cue, i) => {
    const path = [...base, i];
    rows.push({ cue, depth, path });
    if (cue.cues && !collapsed.has(cue.id)) rows.push(...flatten(cue.cues, collapsed, depth + 1, path));
  });
  return rows;
}

export function* walk(cues: Cue[]): Generator<Cue> {
  for (const cue of cues) {
    yield cue;
    if (cue.cues) yield* walk(cue.cues);
  }
}

/**
 * How the app names a cue: "12 · Rain", "12", "Rain"; with neither number nor
 * name, its type and where it is ("audio cue, #4 in Main") if `where` is given.
 */
export function cueLabel(cue: Cue, where?: string): string {
  const parts = [cue.number, cue.name].map((p) => (p == null ? "" : String(p).trim())).filter(Boolean);
  if (parts.length) return parts.join(" · ");
  return where ? `${cue.type} cue, ${where}` : `(${cue.type})`;
}

/** Every cue's label, with positions for cues that have neither number nor name; lists too. */
export function cueLabels(show: Show): Map<string, string> {
  const labels = new Map<string, string>();
  for (const list of show.cue_lists) {
    const listName = list.name || "untitled list";
    labels.set(list.id, `List: ${listName}`);
    flatten(list.cues).forEach((row, i) => labels.set(row.cue.id, cueLabel(row.cue, `#${i + 1} in ${listName}`)));
  }
  return labels;
}

/** Set or clear a field: empty values are dropped so the show keeps its defaults. */
export function setField<T extends { [key: string]: unknown }>(obj: T, key: string, value: unknown): T {
  const copy: { [key: string]: unknown } = { ...obj };
  if (value === undefined || value === "") delete copy[key];
  else copy[key] = value;
  return copy as T;
}
