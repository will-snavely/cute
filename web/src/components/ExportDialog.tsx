import { useState } from "react";
import { api } from "../api";
import { download } from "../files";
import type { ApiIssue, ExportResult, Show } from "../types";
import { IssueLine } from "./IssueLine";

type Where = "ask" | "show" | "media";

interface Props {
  show: Show;
  /** How the app names each cue, by id. */
  labels: ReadonlyMap<string, string>;
  /** Show the cue an issue is about (the dialog closes). */
  onGoTo: (issue: ApiIssue) => void;
  onClose: () => void;
}

export function ExportDialog({ show, labels, onGoTo, onClose }: Props) {
  const [where, setWhere] = useState<Where>("ask");
  const [path, setPath] = useState("");
  const [result, setResult] = useState<ExportResult | null>(null);
  const [problems, setProblems] = useState<ApiIssue[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    setError(null);
    setProblems([]);
    setResult(null);
    try {
      const mediaRoot = where === "ask" || !path.trim() ? null : path.trim();
      const outcome = await api.exportQLab(show, mediaRoot, where === "media" ? "media" : "show");
      if ("result" in outcome) setResult(outcome.result);
      else setProblems(outcome.problems);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" role="dialog" aria-label="Export to QLab" onClick={(e) => e.stopPropagation()}>
        <header>
          <h2>Export to QLab 5</h2>
          <button className="close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </header>
        <p className="muted">
          Makes an AppleScript that builds the cues in an open QLab 5 workspace. Run it in Script Editor on the
          show Mac. Fetch the media there first with <code>cute media fetch</code>.
        </p>
        <fieldset>
          <legend>Where the media is on the Mac</legend>
          <label>
            <input type="radio" checked={where === "ask"} onChange={() => setWhere("ask")} /> Ask when the script runs
          </label>
          <label>
            <input type="radio" checked={where === "show"} onChange={() => setWhere("show")} /> The show folder (paths as
            the show gives them)
          </label>
          <label>
            <input type="radio" checked={where === "media"} onChange={() => setWhere("media")} /> The media folder
            itself (the show's media_dir)
          </label>
          {where !== "ask" && (
            <input
              type="text"
              className="path"
              placeholder={where === "show" ? "/Users/me/Shows/My Show" : "/Users/me/Shows/My Show/media"}
              value={path}
              onChange={(e) => setPath(e.target.value)}
            />
          )}
        </fieldset>
        <div className="actions">
          <button className="primary" onClick={run} disabled={busy}>
            {busy ? "Exporting…" : result ? "Export again" : "Export"}
          </button>
          {result && (
            <button onClick={() => download(result.filename, result.script, "text/plain")}>
              Download {result.filename}
            </button>
          )}
        </div>
        {error && <pre className="error-box">{error}</pre>}
        {problems.length > 0 && (
          <section className="export-problems">
            <h3>
              Fix {problems.length === 1 ? "this problem" : `these ${problems.length} problems`} before exporting
            </h3>
            <ul className="problems-list">
              {problems.map((issue, i) => (
                <li key={i}>
                  <IssueLine issue={issue} labels={labels} onGoTo={onGoTo} />
                </li>
              ))}
            </ul>
          </section>
        )}
        {result && (
          <div className="export-result">
            {result.warnings.length > 0 && (
              <section>
                <h3>Not carried over ({result.warnings.length})</h3>
                <ul className="warnings">
                  {result.warnings.map((issue, i) => (
                    <li key={i}>
                      <IssueLine issue={issue} labels={labels} onGoTo={onGoTo} />
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {result.setup_sheet.length > 0 && (
              <section>
                <h3>Set up in QLab by hand</h3>
                <pre>{result.setup_sheet.join("\n")}</pre>
              </section>
            )}
            <section>
              <h3>Script</h3>
              <pre className="script">{result.script}</pre>
            </section>
          </div>
        )}
      </div>
    </div>
  );
}
