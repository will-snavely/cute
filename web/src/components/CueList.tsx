import { useState, type DragEvent } from "react";
import { cssColor } from "../colors";
import { levelsSummary } from "../lighting";
import { flatten, type DropPosition, type Path } from "../tree";
import type { Cue } from "../types";

interface Props {
  cues: Cue[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  /** Drag and drop: move a cue before/after another, into a group, or to the end (target null). */
  onMove?: (id: string, targetId: string | null, position: DropPosition) => void;
  errorIds: ReadonlySet<string>;
  warningIds: ReadonlySet<string>;
  /** Cues whose file isn't in the linked media folder. */
  missingIds?: ReadonlySet<string>;
  labels: ReadonlyMap<string, string>;
  /** Right click on a cue (it is selected first). */
  onContextMenu?: (id: string, x: number, y: number) => void;
}

const CONTINUE_MARK: { [mode: string]: string } = { auto_continue: "↧", auto_follow: "⤓" };

function summary(cue: Cue, labels: ReadonlyMap<string, string>): string {
  if (cue.target) return `→ ${labels.get(cue.target) ?? cue.target}`;
  if (typeof cue.file === "string") return cue.file;
  const source = cue.source;
  if (typeof source === "string") return source;
  const sourceName = source && typeof source === "object" ? (source as { name?: unknown }).name : undefined;
  if (typeof sourceName === "string") return sourceName;
  if (cue.type === "group") return `${cue.cues?.length ?? 0} cues`;
  if (cue.type === "light") return levelsSummary(cue.levels);
  return "";
}

function timeOf(cue: Cue): string {
  if (cue.type === "light" && (cue.up != null || cue.down != null)) {
    const d = cue.duration ?? 3;
    return `↑${cue.up ?? d} ↓${cue.down ?? d}`;
  }
  const d = cue.duration ?? (cue.type === "fade" ? 5 : cue.type === "light" ? 3 : undefined);
  return d === undefined || d === null ? "" : String(d);
}

const STATUS_TITLES: { [status: string]: string } = {
  error: "Has problems",
  warning: "Has warnings",
  missing: "File not found in your media folder",
};

/** Where a drop over a row goes: its top quarter is "before", bottom quarter "after", a group's middle "inside". */
function dropPosition(event: DragEvent<HTMLElement>, isGroup: boolean): DropPosition {
  const rect = event.currentTarget.getBoundingClientRect();
  const ratio = rect.height ? (event.clientY - rect.top) / rect.height : 0.5;
  if (isGroup) return ratio < 0.25 ? "before" : ratio > 0.75 ? "after" : "inside";
  return ratio < 0.5 ? "before" : "after";
}

export function CueListView({
  cues,
  selectedId,
  onSelect,
  onMove,
  errorIds,
  warningIds,
  missingIds = new Set(),
  labels,
  onContextMenu,
}: Props) {
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [dragging, setDragging] = useState<{ id: string; path: Path } | null>(null);
  const [drop, setDrop] = useState<{ id: string | null; position: DropPosition } | null>(null);

  /** A cue can't go into itself, or a group into its own contents. */
  const canDropOn = (path: Path) =>
    dragging !== null && !(path.length >= dragging.path.length && dragging.path.every((p, i) => path[i] === p));

  const finish = () => {
    setDragging(null);
    setDrop(null);
  };
  const dropHere = (targetId: string | null, position: DropPosition) => {
    if (dragging && onMove) onMove(dragging.id, targetId, position);
    finish();
  };
  const toggle = (id: string) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const rows = flatten(cues, collapsed);
  if (rows.length === 0) {
    return <div className="empty">No cues yet. Add one with the buttons above.</div>;
  }
  return (
    <div className="cue-table" onDragEnd={finish}>
    <table className="cues">
      <thead>
        <tr>
          <th className="col-status" />
          <th className="col-number">#</th>
          <th>Name</th>
          <th className="col-type">Type</th>
          <th>Target / file</th>
          <th className="col-time">Duration</th>
          <th className="col-continue" title="Continue">↧</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ cue, depth, path }) => {
          const status = errorIds.has(cue.id)
            ? "error"
            : warningIds.has(cue.id)
              ? "warning"
              : missingIds.has(cue.id)
                ? "missing"
                : "";
          return (
            <tr
              key={cue.id}
              className={[
                cue.id === selectedId ? "selected" : "",
                cue.armed === false ? "disarmed" : "",
                dragging?.id === cue.id ? "dragging" : "",
                drop?.id === cue.id ? `drop-${drop.position}` : "",
              ].join(" ")}
              onClick={() => onSelect(cue.id)}
              onContextMenu={(e) => {
                if (!onContextMenu) return;
                e.preventDefault();
                onSelect(cue.id);
                onContextMenu(cue.id, e.clientX, e.clientY);
              }}
              aria-selected={cue.id === selectedId}
              draggable={Boolean(onMove)}
              onDragStart={(e) => {
                e.dataTransfer?.setData("text/plain", cueLabelFor(cue, labels));
                if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
                setDragging({ id: cue.id, path });
                onSelect(cue.id);
              }}
              onDragOver={(e) => {
                if (!canDropOn(path)) return;
                e.preventDefault();
                e.stopPropagation();
                const position = dropPosition(e, cue.type === "group");
                if (drop?.id !== cue.id || drop.position !== position) setDrop({ id: cue.id, position });
              }}
              onDrop={(e) => {
                if (!canDropOn(path)) return;
                e.preventDefault();
                e.stopPropagation();
                dropHere(cue.id, dropPosition(e, cue.type === "group"));
              }}
            >
              <td
                className="col-status"
                style={cssColor(cue.color) ? { boxShadow: `inset 4px 0 0 ${cssColor(cue.color)}` } : undefined}
                title={typeof cue.color === "string" ? `Color: ${cue.color}` : undefined}
              >
                {status && <span className={`dot ${status}`} title={STATUS_TITLES[status]} />}
              </td>
              <td className="col-number">{cue.number}</td>
              <td style={{ paddingLeft: `${0.5 + depth * 1.25}rem` }}>
                {cue.type === "group" && (
                  <button
                    className="twisty"
                    onClick={(e) => {
                      e.stopPropagation();
                      toggle(cue.id);
                    }}
                  >
                    {collapsed.has(cue.id) ? "▸" : "▾"}
                  </button>
                )}
                {cue.name || <span className="muted">(untitled)</span>}
              </td>
              <td className="col-type">
                <span className={`badge type-${cue.type}`}>{cue.type}</span>
              </td>
              <td className="summary">{summary(cue, labels)}</td>
              <td className="col-time">{timeOf(cue)}</td>
              <td className="col-continue">{CONTINUE_MARK[String(cue.continue)] ?? ""}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
    {onMove && (
      <div
        className={`drop-end${dragging ? " active" : ""}${drop?.id === null ? " over" : ""}`}
        data-testid="drop-end"
        onDragOver={(e) => {
          if (!dragging) return;
          e.preventDefault();
          if (drop?.id !== null) setDrop({ id: null, position: "after" });
        }}
        onDragLeave={() => drop?.id === null && setDrop(null)}
        onDrop={(e) => {
          if (!dragging) return;
          e.preventDefault();
          dropHere(null, "after");
        }}
      >
        {dragging && "Drop here to move to the end of the list"}
      </div>
    )}
    </div>
  );
}

const cueLabelFor = (cue: Cue, labels: ReadonlyMap<string, string>) => labels.get(cue.id) ?? cue.id;
