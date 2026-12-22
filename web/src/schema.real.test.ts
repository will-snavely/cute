// The inspector against the real show schema (schema/cutey.schema.json).
import { describe, expect, it } from "vitest";
import schema from "../../schema/cutey.schema.json";
import { cueSchema, fieldsOf } from "./schema";
import { CUE_TYPES } from "./tree";
import type { JsonSchema } from "./types";

const root = schema as JsonSchema;

const kinds = (type: string) =>
  Object.fromEntries(fieldsOf(cueSchema(root, type)!, root).map((f) => [f.key, f.kind.kind]));

describe("real schema", () => {
  it("has a model for every cue type the editor can add", () => {
    for (const type of CUE_TYPES) expect(cueSchema(root, type), type).not.toBeNull();
  });

  it("gives audio cues sensible widgets", () => {
    const k = kinds("audio");
    expect(k).toMatchObject({
      number: "text",
      name: "text",
      file: "text",
      source: "yaml",
      continue: "enum",
      pre_wait: "flex",
      level: "flex",
      outputs: "yaml",
      triggers: "yaml",
      armed: "boolean",
      retrigger: "enum",
    });
    expect(k).not.toHaveProperty("type");
  });

  it("gives fade cues a target picker and an enum curve", () => {
    expect(kinds("fade")).toMatchObject({ target: "cue", curve: "enum", duration: "flex" });
  });

  it("builds the show settings form", () => {
    const keys = fieldsOf(root, root, ["cutey", "cue_lists"]).map((f) => f.key);
    expect(keys).toEqual(expect.arrayContaining(["title", "notes", "media_dir", "audio", "video", "media_folders"]));
  });
});
