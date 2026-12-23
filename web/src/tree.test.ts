import { describe, expect, it } from "vitest";
import { availableMoves, cueLabels, defaultTarget, findPath, flatten, groupCue, indent, ungroup, insertAfter, moveBy, moveTo, outdent, removeAt, setField } from "./tree";
import type { Cue, Show } from "./types";

const memo = (id: string): Cue => ({ type: "memo", id });
const group = (id: string, cues: Cue[]): Cue => ({ type: "group", id, cues });

const ids = (cues: Cue[]): unknown => cues.map((c) => (c.cues ? { [c.id]: ids(c.cues) } : c.id));

describe("tree", () => {
  const cues = [memo("a"), group("g", [memo("b"), memo("c")]), memo("d")];

  it("knows which moves would change anything", () => {
    expect(availableMoves(cues, null)).toEqual({ up: false, down: false, indent: false, outdent: false });
    expect(availableMoves(cues, "a")).toEqual({ up: false, down: true, indent: false, outdent: false });
    expect(availableMoves(cues, "d")).toEqual({ up: true, down: false, indent: true, outdent: false });
    expect(availableMoves(cues, "b")).toEqual({ up: false, down: true, indent: false, outdent: true });
    expect(availableMoves(cues, "c")).toEqual({ up: true, down: false, indent: false, outdent: true });
  });

  it("groups a cue in its place, and ungroups", () => {
    const wrapped = groupCue(cues, "b", group("n", []));
    expect(wrapped[1].cues!.map((c) => c.id)).toEqual(["n", "c"]);
    expect(wrapped[1].cues![0].cues!.map((c) => c.id)).toEqual(["b"]);
    expect(ungroup(wrapped, "n")).toEqual(cues);
    expect(ungroup(cues, "g").map((c) => c.id)).toEqual(["a", "b", "c", "d"]);
    expect(ungroup(cues, "a")).toBe(cues);
  });

  it("targets the selected cue from new start, stop, pause and fade cues", () => {
    const audio: Cue = { type: "audio", id: "s" };
    expect(defaultTarget("start", memo("a"))).toBe("a");
    expect(defaultTarget("stop", group("g", []))).toBe("g");
    expect(defaultTarget("pause", audio)).toBe("s");
    expect(defaultTarget("fade", audio)).toBe("s");
    expect(defaultTarget("fade", group("g", []))).toBe("g");
    expect(defaultTarget("fade", memo("a"))).toBeUndefined(); // nothing to fade
    expect(defaultTarget("memo", audio)).toBeUndefined();
    expect(defaultTarget("start", null)).toBeUndefined();
  });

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

  it("moves a cue by drag and drop", () => {
    expect(ids(moveTo(cues, "a", "g", "inside"))).toEqual([{ g: ["b", "c", "a"] }, "d"]);
    expect(ids(moveTo(cues, "d", "b", "before"))).toEqual(["a", { g: ["d", "b", "c"] }]);
    expect(ids(moveTo(cues, "b", "d", "after"))).toEqual(["a", { g: ["c"] }, "d", "b"]);
    expect(ids(moveTo(cues, "c", null, "after"))).toEqual(["a", { g: ["b"] }, "d", "c"]);
    expect(ids(moveTo(cues, "a", "c", "after"))).toEqual([{ g: ["b", "c", "a"] }, "d"]);
  });

  it("refuses impossible drops", () => {
    expect(moveTo(cues, "g", "b", "before")).toBe(cues); // a group into itself
    expect(moveTo(cues, "a", "a", "after")).toBe(cues);
    expect(moveTo(cues, "a", "d", "inside")).toBe(cues); // d isn't a group
    const nested = [group("outer", [group("inner", [])])];
    expect(moveTo(nested, "outer", "inner", "inside")).toBe(nested);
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

  it("labels cues by number and name, else by type and position", () => {
    const show = {
      cute: 1,
      cue_lists: [
        {
          id: "l",
          name: "Main",
          cues: [
            { type: "audio", id: "a", number: "3", name: "Rain" },
            { type: "audio", id: "b", name: "Thunder" },
            group("g", [{ type: "memo", id: "m" }]),
          ],
        },
      ],
    } as unknown as Show;
    const labels = cueLabels(show);
    expect(labels.get("a")).toBe("3 · Rain");
    expect(labels.get("b")).toBe("Thunder");
    expect(labels.get("g")).toBe("group cue, #3 in Main");
    expect(labels.get("m")).toBe("memo cue, #4 in Main");
    expect(labels.get("l")).toBe("List: Main");
  });

  it("drops empty fields", () => {
    expect(setField({ a: 1, b: 2 }, "b", "")).toEqual({ a: 1 });
    expect(setField({ a: 1 }, "b", 0)).toEqual({ a: 1, b: 0 });
  });
});
