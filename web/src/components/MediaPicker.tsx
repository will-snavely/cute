import { useMemo, useState } from "react";
import { formatSize, kindOf, type MediaFolder, type MediaKind } from "../media";

interface Props {
  folder: MediaFolder;
  kinds: MediaKind[] | null;
  current: string | null;
  onPick: (path: string) => void;
  onChangeFolder: () => void;
  onClose: () => void;
}

/** Choose a file from the linked media folder. */
export function MediaPicker({ folder, kinds, current, onPick, onChangeFolder, onClose }: Props) {
  const [query, setQuery] = useState("");
  const [allKinds, setAllKinds] = useState(false);
  const files = useMemo(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return folder.files.filter((f) => {
      if (!allKinds && kinds) {
        const kind = kindOf(f.path);
        if (!kind || !kinds.includes(kind)) return false;
      }
      const path = f.path.toLowerCase();
      return words.every((w) => path.includes(w));
    });
  }, [folder, kinds, query, allKinds]);
  const shown = files.slice(0, 500);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal media-picker" role="dialog" aria-label="Choose a media file" onClick={(e) => e.stopPropagation()}>
        <header>
          <h2>Choose a file from “{folder.name}”</h2>
          <button className="close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </header>
        <div className="picker-controls">
          <input
            type="text"
            autoFocus
            placeholder="Search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && files.length === 1) onPick(files[0].path);
              if (e.key === "Escape") onClose();
            }}
            aria-label="Search files"
          />
          {kinds && (
            <label className="all-kinds">
              <input type="checkbox" checked={allKinds} onChange={(e) => setAllKinds(e.target.checked)} /> All files
            </label>
          )}
          <button onClick={onChangeFolder}>Change folder…</button>
        </div>
        {shown.length === 0 ? (
          <p className="empty">
            {folder.files.length === 0
              ? "This folder is empty."
              : `No ${kinds && !allKinds ? kinds.join(" or ") + " " : ""}files${query ? " match" : ""}.`}
          </p>
        ) : (
          <ul className="file-list">
            {shown.map((f) => (
              <li key={f.path}>
                <button className={f.path === current ? "current" : ""} onClick={() => onPick(f.path)}>
                  <span className="file-path">
                    {f.path.includes("/") && <span className="muted">{f.path.slice(0, f.path.lastIndexOf("/") + 1)}</span>}
                    {f.path.slice(f.path.lastIndexOf("/") + 1)}
                  </span>
                  <span className="muted">{formatSize(f.size)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {files.length > shown.length && <p className="muted">Showing 500 of {files.length}. Search to narrow it down.</p>}
        {folder.truncated && <p className="muted">This folder is very large; only the first 20,000 files are listed.</p>}
      </div>
    </div>
  );
}
