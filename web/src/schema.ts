// Turn the show file's JSON Schema into inspector fields.

import type { JsonSchema } from "./types";

export type FieldKind =
  | { kind: "text"; multiline: boolean }
  | { kind: "number"; integer: boolean; min?: number; max?: number }
  | { kind: "flex" } // a number or a string such as "5s" or "-inf"
  | { kind: "boolean" }
  | { kind: "enum"; options: string[] }
  | { kind: "cue" } // the id of another cue
  | { kind: "file" } // a media path relative to the show file
  | { kind: "color" } // a cue color: a QLab color name or #rrggbb
  | { kind: "levels" } // a light cue's levels, edited against the rig
  | { kind: "source" } // where a media cue's file is downloaded from: a URL or a Drive file
  | { kind: "code" } // a script cue's code
  | { kind: "yaml" }; // anything structured: edited as YAML text

export interface Field {
  key: string;
  title: string;
  description?: string;
  default?: unknown;
  required: boolean;
  kind: FieldKind;
}

const HIDDEN = new Set(["type", "cues"]);
const FIRST = ["number", "name", "id", "target", "levels", "file", "source", "code", "notes"];

function resolve(schema: JsonSchema, root: JsonSchema): JsonSchema {
  let s = schema;
  while (s && typeof s.$ref === "string") {
    const name = s.$ref.replace("#/$defs/", "");
    s = { ...root.$defs[name], ...Object.fromEntries(Object.entries(s).filter(([k]) => k !== "$ref")) };
  }
  return s;
}

/** The schema without a `null` alternative (optional fields). */
function nonNull(schema: JsonSchema, root: JsonSchema): JsonSchema {
  const s = resolve(schema, root);
  if (Array.isArray(s.anyOf)) {
    const rest = s.anyOf.filter((a: JsonSchema) => a.type !== "null");
    if (rest.length === 1) return { ...s, ...resolve(rest[0], root), anyOf: undefined };
    return { ...s, anyOf: rest };
  }
  return s;
}

function scalarTypes(s: JsonSchema): string[] | null {
  if (typeof s.type === "string") return [s.type];
  if (Array.isArray(s.type)) return s.type;
  if (Array.isArray(s.anyOf) && s.anyOf.every((a: JsonSchema) => typeof a.type === "string")) {
    return s.anyOf.map((a: JsonSchema) => a.type);
  }
  return null;
}

export function fieldKind(key: string, schema: JsonSchema, root: JsonSchema): FieldKind {
  if (key === "target") return { kind: "cue" };
  if (key === "file") return { kind: "file" };
  if (key === "color") return { kind: "color" };
  if (key === "levels") return { kind: "levels" };
  if (key === "source") return { kind: "source" };
  if (key === "code") return { kind: "code" };
  const s = nonNull(schema, root);
  if (Array.isArray(s.enum)) return { kind: "enum", options: s.enum };
  const types = scalarTypes(s);
  if (!types || types.some((t) => t === "array" || t === "object")) return { kind: "yaml" };
  if (types.length === 1) {
    const [t] = types;
    if (t === "boolean") return { kind: "boolean" };
    if (t === "integer" || t === "number") {
      return { kind: "number", integer: t === "integer", min: s.minimum, max: s.maximum };
    }
    if (t === "string") return { kind: "text", multiline: key === "notes" };
  }
  if (types.includes("string") && types.every((t) => t === "string" || t === "number" || t === "integer")) {
    // Cue numbers are strings that happen to look like numbers.
    return key === "number" ? { kind: "text", multiline: false } : { kind: "flex" };
  }
  return { kind: "yaml" };
}

/** The model for one cue type, found by its `type` constant. */
export function cueSchema(root: JsonSchema, type: string): JsonSchema | null {
  for (const def of Object.values(root.$defs ?? {}) as JsonSchema[]) {
    if (def.properties?.type?.const === type && def.properties?.id) return def;
  }
  return null;
}

export function fieldsOf(model: JsonSchema, root: JsonSchema, hidden: Iterable<string> = HIDDEN): Field[] {
  const skip = new Set(hidden);
  const required = new Set<string>(model.required ?? []);
  const fields = Object.entries(model.properties ?? {})
    .filter(([key]) => !skip.has(key))
    .map(([key, prop]): Field => {
      const s = prop as JsonSchema;
      const r = resolve(s, root);
      return {
        key,
        title: s.title ?? r.title ?? key,
        description: s.description ?? r.description,
        default: s.default,
        required: required.has(key),
        kind: fieldKind(key, s, root),
      };
    });
  const rank = (key: string) => {
    const i = FIRST.indexOf(key);
    return i < 0 ? FIRST.length : i;
  };
  return fields
    .map((f, i) => ({ f, i }))
    .sort((a, b) => rank(a.f.key) - rank(b.f.key) || a.i - b.i)
    .map(({ f }) => f);
}

/** What a text box holds, as the value to store: numbers where the schema wants them. */
export function parseInput(kind: FieldKind, text: string): unknown {
  const trimmed = text.trim();
  if (trimmed === "") return undefined;
  if (kind.kind === "number" || kind.kind === "flex") {
    const n = Number(trimmed);
    if (trimmed !== "" && Number.isFinite(n) && /^-?[\d.]+(e-?\d+)?$/i.test(trimmed)) return n;
    return kind.kind === "flex" ? trimmed : text;
  }
  return text;
}
