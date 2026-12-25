import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import type { CueOption } from "./ObjectForm";

const EXAMPLE = 'if math.random(2) == 1 then\n  show.start("…")\nelse\n  show.start("…")\nend';

const CALLS: [string, string][] = [
  ["show.go(list)", "GO on a cue list"],
  ["show.start(id)", "start a cue or list"],
  ["show.stop(id)", "stop it"],
  ["show.pause(id)", "pause it"],
  ["show.resume(id)", "resume it if paused"],
  ["show.standby(list, cue)", "put the list's playhead on a cue (nil: past the end)"],
  ["show.state(id)", '"idle", "waiting", "running" or "paused"'],
  ["show.cues(id)", "the ids of a group's or list's cues"],
  ["show.log(...)", "write to the player's log (print does too)"],
  ["math.random(m, n)", "a random whole number from m to n"],
];

/** The cues and lists a script names as quoted ids. */
export function namedCues(code: string, options: CueOption[]): CueOption[] {
  return options.filter((o) => code.includes(`"${o.id}"`) || code.includes(`'${o.id}'`));
}

/** A script cue's code: monospace, Tab indents, and cue ids picked by name rather than typed. */
export function CodeInput({
  value,
  onChange,
  cueOptions,
}: {
  value: unknown;
  onChange: (value: unknown) => void;
  cueOptions: CueOption[];
}) {
  const text = typeof value === "string" ? value : "";
  const [draft, setDraft] = useState(text);
  const area = useRef<HTMLTextAreaElement>(null);
  const cursor = useRef<number | null>(null);
  const escaped = useRef(false);

  useEffect(() => {
    if (text !== draft) setDraft(text);
    // Only follow outside changes to the value.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text]);
  useLayoutEffect(() => {
    if (cursor.current !== null && area.current) {
      area.current.selectionStart = area.current.selectionEnd = cursor.current;
      cursor.current = null;
    }
  });

  const change = (next: string, at?: number) => {
    setDraft(next);
    if (at !== undefined) cursor.current = at;
    onChange(next === "" ? undefined : next);
  };
  const insert = (snippet: string) => {
    const el = area.current;
    const start = el ? el.selectionStart : draft.length;
    const end = el ? el.selectionEnd : draft.length;
    change(draft.slice(0, start) + snippet + draft.slice(end), start + snippet.length);
    el?.focus();
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    // Tab indents; Esc first lets Tab leave the box (Shift+Tab always does).
    const plainTab = e.key === "Tab" && !e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey;
    if (plainTab && !escaped.current) {
      e.preventDefault();
      insert("  ");
    }
    escaped.current = e.key === "Escape";
  };

  const named = namedCues(draft, cueOptions);
  const lines = draft.split("\n").length;
  return (
    <>
      <textarea
        ref={area}
        className="code"
        aria-label="Script"
        spellCheck={false}
        autoCapitalize="off"
        autoCorrect="off"
        rows={Math.min(24, Math.max(6, lines + 1))}
        value={draft}
        placeholder={EXAMPLE}
        onChange={(e) => change(e.target.value)}
        onKeyDown={onKeyDown}
      />
      <span className="code-tools">
        <select aria-label="Insert a cue id" value="" onChange={(e) => e.target.value && insert(`"${e.target.value}"`)}>
          <option value="">Insert cue id…</option>
          {cueOptions.map((o) => (
            <option key={o.id} value={o.id}>
              {o.label}
            </option>
          ))}
        </select>
        <span className="muted">Tab indents; Esc, then Tab, moves on.</span>
      </span>
      {named.length > 0 && (
        <span className="code-names" aria-label="Cues this script names">
          <span className="muted">Names:</span>
          {named.map((o) => (
            <span key={o.id} className="code-name" title={o.id}>
              {o.label}
            </span>
          ))}
        </span>
      )}
      <details className="code-help">
        <summary>What a script can do</summary>
        <p className="muted">
          Scripts are Luau, run by the player when the cue's action starts. They can only drive the show: no files,
          network or clock. The web app doesn't run them.
        </p>
        <dl>
          {CALLS.map(([call, does]) => (
            <div key={call}>
              <dt>
                <code>{call}</code>
              </dt>
              <dd>{does}</dd>
            </div>
          ))}
        </dl>
      </details>
    </>
  );
}
