import { dump as dumpYaml, load as loadYaml } from "js-yaml";
import { useEffect, useState } from "react";
import { parseInput, type Field, type FieldKind } from "../schema";
import type { FileStatus } from "../media";
import { CodeInput } from "./CodeInput";
import { ColorInput } from "./ColorInput";
import { LevelsEditor } from "./LevelsEditor";
import { SourceInput, type PickedFile } from "./SourceInput";
import type { Rig } from "../lighting";
import type { ApiIssue } from "../types";

export interface CueOption {
  id: string;
  label: string;
}

/** What a media `file` field needs to offer browsing the user's media folder. */
export interface MediaField {
  browse: () => void;
  /** Null when no media folder is linked. */
  status: (file: string) => FileStatus | null;
  folderName?: string;
  mediaDir: string;
  /** For `source`: choose a Google Drive file. Absent when Drive isn't set up. */
  pickFromDrive?: () => Promise<PickedFile | null>;
}

interface Props {
  fields: Field[];
  value: { [key: string]: unknown };
  onChange: (key: string, value: unknown) => void;
  issues?: ApiIssue[];
  cueOptions?: CueOption[];
  media?: MediaField;
  /** For light cue levels. */
  lighting?: LightingField;
}

export interface LightingField {
  rig: Rig;
  editRig: () => void;
}

/** A form for one object (a cue, a cue list, the show), built from its schema fields. */
export function ObjectForm({ fields, value, onChange, issues = [], cueOptions = [], media, lighting }: Props) {
  return (
    <div className="form">
      {fields.map((field) => {
        const fieldIssues = issues.filter((i) => i.field === field.key);
        // Controls made of several buttons can't sit in a <label>: a click on the label would press the first one.
        const Wrapper = ["color", "levels", "source", "code"].includes(field.kind.kind) ? "div" : "label";
        return (
          <Wrapper
            key={field.key}
            className={`field field-${field.kind.kind}${fieldIssues.length ? " has-error" : ""}`}
            {...(Wrapper === "div" ? { role: "group", "aria-label": field.title } : {})}
          >
            <span className="field-title" title={field.description}>
              {field.title}
              {field.required && <span className="required">*</span>}
            </span>
            <FieldInput
              field={field}
              value={value[field.key]}
              onChange={(v) => onChange(field.key, v)}
              cueOptions={cueOptions}
              media={media}
              lighting={lighting}
            />
            {fieldIssues.map((issue, i) => (
              <span key={i} className="field-error">
                {issue.message}
              </span>
            ))}
          </Wrapper>
        );
      })}
    </div>
  );
}

function placeholderFor(field: Field): string {
  const d = field.default;
  if (d === undefined || d === null || d === "") return "";
  return typeof d === "object" ? "" : String(d);
}

interface InputProps {
  field: Field;
  value: unknown;
  onChange: (value: unknown) => void;
  cueOptions: CueOption[];
  media?: MediaField;
  lighting?: LightingField;
}

function FieldInput({ field, value, onChange, cueOptions, media, lighting }: InputProps) {
  const kind = field.kind;
  switch (kind.kind) {
    case "boolean": {
      const checked = value === undefined ? Boolean(field.default) : Boolean(value);
      return (
        <input
          type="checkbox"
          checked={checked}
          onChange={(e) => onChange(e.target.checked === field.default ? undefined : e.target.checked)}
        />
      );
    }
    case "enum":
      return (
        <select value={value === undefined ? "" : String(value)} onChange={(e) => onChange(e.target.value || undefined)}>
          <option value="">{field.default != null ? `${field.default} (default)` : "—"}</option>
          {kind.options.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
      );
    case "cue": {
      const current = typeof value === "string" ? value : "";
      const known = cueOptions.some((o) => o.id === current);
      return (
        <select value={current} onChange={(e) => onChange(e.target.value || undefined)}>
          <option value="">—</option>
          {!known && current && <option value={current}>{current} (missing)</option>}
          {cueOptions.map((o) => (
            <option key={o.id} value={o.id}>
              {o.label}
            </option>
          ))}
        </select>
      );
    }
    case "yaml":
      return <YamlInput value={value} onChange={onChange} />;
    case "code":
      return <CodeInput value={value} onChange={onChange} cueOptions={cueOptions} />;
    case "color":
      return <ColorInput value={value} onChange={onChange} />;
    case "source":
      return <SourceInput value={value} onChange={onChange} pickFromDrive={media?.pickFromDrive} />;
    case "levels":
      return <LevelsEditor value={value} rig={lighting?.rig ?? {}} onChange={onChange} onEditRig={lighting?.editRig} />;
    case "file": {
      const text = typeof value === "string" ? value : "";
      const status = media && text ? media.status(text) : null;
      return (
        <>
          <span className="file-input">
            <TextInput kind={kind} value={value} placeholder="media/…" onChange={onChange} />
            {media && (
              <button type="button" onClick={media.browse} title="Choose a file from your media folder">
                Browse…
              </button>
            )}
          </span>
          {status === "found" && <span className="field-note ok">✓ In your media folder</span>}
          {status === "missing" && (
            <span className="field-note warning">Not found in your media folder “{media!.folderName}”</span>
          )}
          {status === "outside" && (
            <span className="field-note muted">Outside the show's media folder ({media!.mediaDir || "the show folder"})</span>
          )}
        </>
      );
    }
    default:
      return <TextInput kind={kind} value={value} placeholder={placeholderFor(field)} onChange={onChange} />;
  }
}

function toText(value: unknown): string {
  return value === undefined || value === null ? "" : String(value);
}

/** A text box that keeps what was typed ("2." stays "2.") while storing the parsed value. */
function TextInput({
  kind,
  value,
  placeholder,
  onChange,
}: {
  kind: FieldKind;
  value: unknown;
  placeholder: string;
  onChange: (value: unknown) => void;
}) {
  const [draft, setDraft] = useState(toText(value));
  useEffect(() => {
    if (parseInput(kind, draft) !== value && !(draft === "" && value === undefined)) setDraft(toText(value));
    // Only follow outside changes to the value.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
  const change = (text: string) => {
    setDraft(text);
    onChange(parseInput(kind, text));
  };
  if (kind.kind === "text" && kind.multiline) {
    return <textarea rows={3} value={draft} placeholder={placeholder} onChange={(e) => change(e.target.value)} />;
  }
  return <input type="text" value={draft} placeholder={placeholder} onChange={(e) => change(e.target.value)} />;
}

/** Structured values (outputs, triggers, sources...) as YAML text, stored when it parses. */
function YamlInput({ value, onChange }: { value: unknown; onChange: (value: unknown) => void }) {
  const dump = (v: unknown) => (v === undefined ? "" : dumpYaml(v, { flowLevel: 3 }).trimEnd());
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
      <textarea
        className="yaml"
        spellCheck={false}
        rows={Math.min(10, Math.max(2, draft.split("\n").length))}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
      />
      {error && <span className="field-error">YAML: {error}</span>}
    </>
  );
}
