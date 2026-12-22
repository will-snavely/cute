import { useState } from "react";
import { cssColor } from "../colors";
import { flatten } from "../tree";
import type { Cue } from "../types";

interface Props {
  cues: Cue[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  errorIds: ReadonlySet<string>;
  warningIds: ReadonlySet<string>;
  /** Cues whose file isn't in the linked media folder. */
  missingIds?: ReadonlySet<string>;
  labels: ReadonlyMap<string, string>;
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
  return "";
}

function timeOf(cue: Cue): string {
  const d = cue.duration ?? (cue.type === "fade" ? 5 : undefined);
  return d === undefined || d === null ? "" : String(d);
}

const STATUS_TITLES: { [status: string]: string } = {
  error: "Has problems",
  warning: "Has warnings",
  missing: "File not found in your media folder",
};

export function CueListView({ cues, selectedId, onSelect, errorIds, warningIds, missingIds = new Set(), labels }: Props) {
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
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
        {rows.map(({ cue, depth }) => {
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
              className={`${cue.id === selectedId ? "selected" : ""} ${cue.armed === false ? "disarmed" : ""}`}
              onClick={() => onSelect(cue.id)}
              aria-selected={cue.id === selectedId}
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
  );
}
