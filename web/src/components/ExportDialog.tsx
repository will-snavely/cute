import { useState } from "react";
import { api } from "../api";
import { download, fromBase64 } from "../files";
import type { ApiIssue, ExportResult, QlcExportResult, Show } from "../types";
import { IssueLine } from "./IssueLine";

type Where = "ask" | "show" | "media";
type Target = "qlab" | "qlc";

const TARGET_KEY = "cute.exportTarget";

interface Props {
  show: Show;
  /** How the app names each cue, by id. */
  labels: ReadonlyMap<string, string>;
  /** Show the cue an issue is about (the dialog closes). */
  onGoTo: (issue: ApiIssue) => void;
  onClose: () => void;
}

export function ExportDialog({ show, labels, onGoTo, onClose }: Props) {
  const [target, setTargetState] = useState<Target>(() =>
    localStorage.getItem(TARGET_KEY) === "qlc" ? "qlc" : "qlab",
  );
  const [where, setWhere] = useState<Where>("ask");
  const [path, setPath] = useState("");
  const [qlab, setQlab] = useState<ExportResult | null>(null);
  const [qlc, setQlc] = useState<QlcExportResult | null>(null);
  const [problems, setProblems] = useState<ApiIssue[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const clear = () => {
    setError(null);
    setProblems([]);
    setQlab(null);
    setQlc(null);
  };

  const setTarget = (t: Target) => {
    setTargetState(t);
    localStorage.setItem(TARGET_KEY, t);
    clear();
  };

  const run = async () => {
    setBusy(true);
    clear();
    try {
      if (target === "qlab") {
        const mediaRoot = where === "ask" || !path.trim() ? null : path.trim();
        const outcome = await api.exportQLab(show, mediaRoot, where === "media" ? "media" : "show");
        if ("result" in outcome) setQlab(outcome.result);
        else setProblems(outcome.problems);
      } else {
        const outcome = await api.exportQLC(show);
        if ("result" in outcome) setQlc(outcome.result);
        else setProblems(outcome.problems);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const result = qlab ?? qlc;
  const toolName = target === "qlab" ? "QLab" : "QLC+";

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" role="dialog" aria-label="Export" onClick={(e) => e.stopPropagation()}>
        <header>
          <h2>Export</h2>
          <button className="close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </header>
        <fieldset className="export-target">
          <legend>Export for</legend>
          <label>
            <input type="radio" checked={target === "qlab"} onChange={() => setTarget("qlab")} /> QLab 5
          </label>
          <label>
            <input type="radio" checked={target === "qlc"} onChange={() => setTarget("qlc")} /> QLC+ 4
          </label>
        </fieldset>
        {target === "qlab" ? (
          <>
            <p className="muted">
              Makes an AppleScript that builds the cues in an open QLab 5 workspace. Run it in Script Editor on the
              show Mac. Fetch the media there first with <code>cute media fetch</code>.
            </p>
            <fieldset>
              <legend>Where the media is on the Mac</legend>
              <label>
                <input type="radio" checked={where === "ask"} onChange={() => setWhere("ask")} /> Ask when the script
                runs
              </label>
              <label>
                <input type="radio" checked={where === "show"} onChange={() => setWhere("show")} /> The show folder
                (paths as the show gives them)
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
          </>
        ) : (
          <p className="muted">
            Makes a QLC+ workspace: the rig's fixtures and patch, a scene for each light cue, and a cue list in the
            Virtual Console for each list. Audio and video cues become buttons. Unzip it into the show folder, next
            to the show file, so media paths work, and keep the fixture definitions beside the workspace.
          </p>
        )}
        <div className="actions">
          <button className="primary" onClick={run} disabled={busy}>
            {busy ? "Exporting…" : result ? "Export again" : "Export"}
          </button>
          {qlab && (
            <button onClick={() => download(qlab.filename, qlab.script, "text/plain")}>Download {qlab.filename}</button>
          )}
          {qlc && (
            <button onClick={() => download(qlc.filename, fromBase64(qlc.archive), "application/zip")}>
              Download {qlc.filename}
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
                <h3>Set up in {toolName} by hand</h3>
                <pre>{result.setup_sheet.join("\n")}</pre>
              </section>
            )}
            {qlab && (
              <section>
                <h3>Script</h3>
                <pre className="script">{qlab.script}</pre>
              </section>
            )}
            {qlc && (
              <section>
                <h3>In the zip</h3>
                <ul className="file-list">
                  {qlc.files.map((name) => (
                    <li key={name}>
                      <code>{name}</code>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
