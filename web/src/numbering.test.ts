import { describe, expect, it } from "vitest";
import { numberBetween, numericValue, suggestNumber } from "./numbering";
import type { Cue, Show } from "./types";

const none = new Set<string>();

describe("numberBetween", () => {
  it("counts on at the end", () => {
    expect(numberBetween(null, null, none)).toBe("1");
    expect(numberBetween(3, null, none)).toBe("4");
    expect(numberBetween(3.5, null, none)).toBe("4");
  });

  it("uses decimals only when it has to", () => {
    expect(numberBetween(1, 2, none)).toBe("1.1");
    expect(numberBetween(1.1, 2, none)).toBe("1.2");
    expect(numberBetween(1.9, 2, none)).toBe("1.91");
    expect(numberBetween(1, 1.1, none)).toBe("1.01");
    expect(numberBetween(1, 5, none)).toBe("2");
    expect(numberBetween(1.25, 1.3, none)).toBe("1.26");
  });

  it("goes before the first cue", () => {
    expect(numberBetween(null, 5, none)).toBe("1");
    expect(numberBetween(null, 1, none)).toBe("0.1");
  });

  it("skips numbers already in use", () => {
    expect(numberBetween(1, null, new Set(["2", "3"]))).toBe("4");
    expect(numberBetween(1, 2, new Set(["1.1"]))).toBe("1.2");
  });

  it("gives up rather than going past three decimals", () => {
    expect(numberBetween(1.001, 1.002, none)).toBeUndefined();
  });

  it("has no float noise", () => {
    expect(numberBetween(0.2, 0.4, none)).toBe("0.3");
  });
});

describe("numericValue", () => {
  it("reads plain decimals only", () => {
    expect(numericValue("12")).toBe(12);
    expect(numericValue("1.10")).toBe(1.1);
    expect(numericValue("A")).toBeNull();
    expect(numericValue("12a")).toBeNull();
    expect(numericValue(undefined)).toBeNull();
  });
});

const cue = (id: string, number?: string, cues?: Cue[]): Cue => ({ type: cues ? "group" : "memo", id, number, cues });
const show = (...cues: Cue[]): Show => ({ cute: 1, cue_lists: [{ id: "main", cues }] }) as unknown as Show;

describe("suggestNumber", () => {
  it("numbers from the neighbors in list order", () => {
    expect(suggestNumber(show(cue("a", "1"), cue("b", "2"), cue("new")), 0, "new")).toBe("3");
    expect(suggestNumber(show(cue("a", "1"), cue("new"), cue("b", "2")), 0, "new")).toBe("1.1");
    expect(suggestNumber(show(cue("new")), 0, "new")).toBe("1");
  });

  it("skips unnumbered and lettered cues when looking for neighbors", () => {
    expect(suggestNumber(show(cue("a", "4"), cue("b"), cue("c", "A"), cue("new")), 0, "new")).toBe("5");
  });

  it("looks inside groups", () => {
    const s = show(cue("g", "1", [cue("x", "1.5"), cue("new")]), cue("b", "2"));
    expect(suggestNumber(s, 0, "new")).toBe("1.6");
  });

  it("keeps numbers unique across lists", () => {
    const s = {
      cute: 1,
      cue_lists: [
        { id: "one", cues: [cue("a", "1"), cue("new")] },
        { id: "two", cues: [cue("b", "2")] },
      ],
    } as unknown as Show;
    expect(suggestNumber(s, 0, "new")).toBe("3");
  });

  it("copes with neighbors out of order", () => {
    expect(suggestNumber(show(cue("a", "5"), cue("new"), cue("b", "2")), 0, "new")).toBe("6");
  });
});
