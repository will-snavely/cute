import { useState } from "react";
import { api } from "../api";
import { download } from "../files";
import type { ExportResult, Show } from "../types";

type Where = "ask" | "show" | "media";

export function ExportDialog({ show, onClose }: { show: Show; onClose: () => void }) {
  const [where, setWhere] = useState<Where>("ask");
  const [path, setPath] = useState("");
  const [result, setResult] = useState<ExportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const mediaRoot = where === "ask" || !path.trim() ? null : path.trim();
      setResult(await api.exportQLab(show, mediaRoot, where === "media" ? "media" : "show"));
    } catch (e) {
      setResult(null);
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
          show Mac. Fetch the media there first with <code>cutey media fetch</code>.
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
        {result && (
          <div className="export-result">
            {result.warnings.length > 0 && (
              <section>
                <h3>Not carried over ({result.warnings.length})</h3>
                <ul className="warnings">
                  {result.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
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
