import { describe, expect, it } from "vitest";
import { cueSchema, fieldKind, fieldsOf, parseInput } from "./schema";

const root = {
  $defs: {
    ContinueMode: { enum: ["none", "auto_continue"], type: "string" },
    StopCue: {
      properties: {
        id: { type: "string" },
        type: { const: "stop" },
        name: { type: "string", default: "" },
        target: { type: "string" },
        number: { type: ["string", "number"], default: "" },
        continue: { $ref: "#/$defs/ContinueMode", default: "none" },
        post_wait: { anyOf: [{ type: "number" }, { type: "string" }], default: 0 },
        color: { anyOf: [{ type: "string" }, { type: "null" }], default: null },
        armed: { type: "boolean", default: true },
        triggers: { type: "array", items: {} },
        play_count: { type: "integer", minimum: 1 },
      },
      required: ["target"],
    },
  },
};

describe("schema fields", () => {
  const model = cueSchema(root, "stop")!;

  it("finds a cue model by type", () => {
    expect(model).toBe(root.$defs.StopCue);
    expect(cueSchema(root, "nope")).toBeNull();
  });

  it("picks a widget for each field", () => {
    const kinds = Object.fromEntries(fieldsOf(model, root).map((f) => [f.key, f.kind.kind]));
    expect(kinds).toEqual({
      number: "text",
      name: "text",
      id: "text",
      target: "cue",
      continue: "enum",
      post_wait: "flex",
      color: "color",
      armed: "boolean",
      triggers: "yaml",
      play_count: "number",
    });
  });

  it("puts the usual fields first", () => {
    expect(fieldsOf(model, root).slice(0, 4).map((f) => f.key)).toEqual(["number", "name", "id", "target"]);
  });

  it("reads enum options through $ref", () => {
    expect(fieldKind("continue", model.properties.continue, root)).toEqual({
      kind: "enum",
      options: ["none", "auto_continue"],
    });
  });

  it("parses typed input", () => {
    expect(parseInput({ kind: "flex" }, "2.5")).toBe(2.5);
    expect(parseInput({ kind: "flex" }, "500ms")).toBe("500ms");
    expect(parseInput({ kind: "flex" }, "-inf")).toBe("-inf");
    expect(parseInput({ kind: "number", integer: true }, "3")).toBe(3);
    expect(parseInput({ kind: "text", multiline: false }, "")).toBeUndefined();
  });
});
