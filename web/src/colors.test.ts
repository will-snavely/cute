import { describe, expect, it } from "vitest";
import { cssColor, namedColor, normalizeColorName, QLAB_COLORS } from "./colors";

describe("cue colors", () => {
  it("has QLab 5's twenty named colors", () => {
    expect(QLAB_COLORS).toHaveLength(20);
    expect(new Set(QLAB_COLORS.map((c) => c.name)).size).toBe(20);
  });

  it("reads names loosely, as the QLab export does", () => {
    expect(normalizeColorName(" Sky_Blue ")).toBe("sky blue");
    expect(namedColor("HOT-PINK")?.name).toBe("hot pink");
    expect(namedColor("chartreuse")).toBeUndefined();
  });

  it("gives a CSS color for named and custom colors", () => {
    expect(cssColor("red")).toBe(QLAB_COLORS.find((c) => c.name === "red")!.hex);
    expect(cssColor("#12ab3F")).toBe("#12ab3F");
    expect(cssColor("chartreuse")).toBeNull();
    expect(cssColor(undefined)).toBeNull();
  });
});
