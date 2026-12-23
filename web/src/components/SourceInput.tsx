import { dump as dumpYaml, load as loadYaml } from "js-yaml";
import { useEffect, useState, type ReactNode } from "react";

/** Where a media cue's file is downloaded from: a URL, a Google Drive file, or a file in a Drive folder. */
interface DriveFileSource {
  google_drive_file: string;
  name?: string | null;
}

export interface PickedFile {
  id: string;
  name: string;
}

interface Props {
  value: unknown;
  onChange: (value: unknown) => void;
  /** Opens Google's picker; absent when Drive isn't set up. */
  pickFromDrive?: () => Promise<PickedFile | null>;
}

function isDriveFile(value: unknown): value is DriveFileSource {
  return typeof value === "object" && value !== null && "google_drive_file" in value;
}

export function SourceInput({ value, onChange, pickFromDrive }: Props) {
  const [busy, setBusy] = useState(false);

  const pick = async () => {
    if (!pickFromDrive) return;
    setBusy(true);
    try {
      const file = await pickFromDrive();
      if (file) onChange({ google_drive_file: file.id, name: file.name });
    } finally {
      setBusy(false);
    }
  };

  const driveButton = (label: string) =>
    pickFromDrive && (
      <button type="button" onClick={pick} disabled={busy} title="Choose a file from your Google Drive">
        {busy ? "Opening…" : label}
      </button>
    );

  if (isDriveFile(value)) {
    return (
      <span className="source-drive">
        <span className="source-chip" title={`Google Drive file id ${value.google_drive_file}`}>
          <span className="muted">Google Drive:</span> {value.name || value.google_drive_file}
        </span>
        {driveButton("Change…")}
        <button type="button" onClick={() => onChange(undefined)}>
          Remove
        </button>
      </span>
    );
  }
  if (value !== undefined && typeof value !== "string") {
    // A folder file, or something hand-written: edit it as YAML.
    return (
      <>
        <YamlBox value={value} onChange={onChange} />
        <span className="file-input">{driveButton("From Drive…")}</span>
      </>
    );
  }
  return <UrlInput value={value ?? ""} onChange={onChange} driveButton={driveButton("From Drive…")} />;
}

function UrlInput({
  value,
  onChange,
  driveButton,
}: {
  value: string;
  onChange: (value: unknown) => void;
  driveButton: ReactNode;
}) {
  const [draft, setDraft] = useState(value);
  useEffect(() => {
    // Follow outside changes only, so typing isn't trimmed under the cursor.
    if (draft.trim() !== value) setDraft(value);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
  return (
    <span className="file-input">
      <input
        type="text"
        aria-label="Source URL"
        value={draft}
        placeholder="https://…"
        onChange={(e) => {
          setDraft(e.target.value);
          onChange(e.target.value.trim() || undefined);
        }}
      />
      {driveButton}
    </span>
  );
}

function YamlBox({ value, onChange }: { value: unknown; onChange: (value: unknown) => void }) {
  const dump = (v: unknown) => dumpYaml(v, { flowLevel: 3 }).trimEnd();
  const [draft, setDraft] = useState(dump(value));
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!error) setDraft(dump(value));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
  const commit = () => {
    if (draft.trim() === "") {
      setError(null);
      onChange(undefined);
      return;
    }
    try {
      onChange(loadYaml(draft));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message.split("\n")[0] : String(e));
    }
  };
  return (
    <>
      <textarea className="yaml" spellCheck={false} rows={2} value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={commit} />
      {error && <span className="field-error">YAML: {error}</span>}
    </>
  );
}
