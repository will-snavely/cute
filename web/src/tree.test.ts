import { describe, expect, it } from "vitest";
import { findPath, flatten, indent, insertAfter, moveBy, outdent, removeAt, setField } from "./tree";
import type { Cue } from "./types";

const memo = (id: string): Cue => ({ type: "memo", id });
const group = (id: string, cues: Cue[]): Cue => ({ type: "group", id, cues });

const ids = (cues: Cue[]): unknown => cues.map((c) => (c.cues ? { [c.id]: ids(c.cues) } : c.id));

describe("tree", () => {
  const cues = [memo("a"), group("g", [memo("b"), memo("c")]), memo("d")];

  it("finds paths", () => {
    expect(findPath(cues, "c")).toEqual([1, 1]);
    expect(findPath(cues, "zz")).toBeNull();
  });

  it("inserts after the selection", () => {
    expect(ids(insertAfter(cues, "b", memo("n")))).toEqual(["a", { g: ["b", "n", "c"] }, "d"]);
    expect(ids(insertAfter(cues, null, memo("n")))).toEqual(["a", { g: ["b", "c"] }, "d", "n"]);
  });

  it("moves within siblings", () => {
    expect(ids(moveBy(cues, "c", -1))).toEqual(["a", { g: ["c", "b"] }, "d"]);
    expect(ids(moveBy(cues, "a", -1))).toEqual(ids(cues));
  });

  it("indents into the group above and outdents back out", () => {
    const indented = indent(cues, "d");
    expect(ids(indented)).toEqual(["a", { g: ["b", "c", "d"] }]);
    expect(ids(outdent(indented, "b"))).toEqual(["a", { g: ["c", "d"] }, "b"]);
    expect(indent(cues, "a")).toBe(cues);
  });

  it("removes", () => {
    expect(ids(removeAt(cues, [1, 0]))).toEqual(["a", { g: ["c"] }, "d"]);
  });

  it("leaves the original alone", () => {
    moveBy(cues, "c", -1);
    expect(ids(cues)).toEqual(["a", { g: ["b", "c"] }, "d"]);
  });

  it("flattens, skipping collapsed groups", () => {
    expect(flatten(cues).map((r) => [r.cue.id, r.depth])).toEqual([
      ["a", 0], ["g", 0], ["b", 1], ["c", 1], ["d", 0],
    ]);
    expect(flatten(cues, new Set(["g"])).map((r) => r.cue.id)).toEqual(["a", "g", "d"]);
  });

  it("drops empty fields", () => {
    expect(setField({ a: 1, b: 2 }, "b", "")).toEqual({ a: 1 });
    expect(setField({ a: 1 }, "b", 0)).toEqual({ a: 1, b: 0 });
  });
});
