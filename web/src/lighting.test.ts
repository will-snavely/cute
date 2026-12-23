import { describe, expect, it } from "vitest";
import {
  attributesOf,
  extraAttributes,
  levelsSummary,
  newFixture,
  nextAddress,
  parseAddress,
  resolve,
  supports,
  targetOptions,
  toLevelValue,
  type Rig,
} from "./lighting";

const rig: Rig = {
  fixture_types: [{ id: "spot", channels: ["intensity", "pan", "pan_fine", "tilt", "cyan", "magenta", "yellow", "zoom"] }],
  fixtures: [
    { id: "f1", name: "Front", address: 1, channel: 1 },
    { id: "led", type: "rgb", address: "1/10" },
    { id: "s1", type: "spot", address: "2/1" },
  ],
  groups: [{ id: "all", name: "Everything", fixtures: ["f1", "led", "s1"] }],
};

describe("lighting", () => {
  it("resolves fixtures and groups", () => {
    expect(resolve(rig, "f1").map((f) => f.id)).toEqual(["f1"]);
    expect(resolve(rig, "all").map((f) => f.id)).toEqual(["f1", "led", "s1"]);
    expect(resolve(rig, "nope")).toEqual([]);
  });

  it("knows what fixtures can do", () => {
    const [f1, led, s1] = rig.fixtures!;
    expect(supports(rig, f1, "intensity")).toBe(true);
    expect(supports(rig, f1, "color")).toBe(false);
    expect(supports(rig, led, "intensity")).toBe(true); // virtual intensity
    expect(supports(rig, led, "color")).toBe(true);
    expect(supports(rig, s1, "color")).toBe(true); // CMY
    expect(extraAttributes(rig, "s1")).toEqual(["pan", "tilt", "zoom"]);
    expect(extraAttributes(rig, "f1")).toEqual([]);
  });

  it("writes an intensity alone as a number", () => {
    expect(attributesOf(80)).toEqual({ intensity: 80 });
    expect(toLevelValue({ intensity: 80 })).toBe(80);
    expect(toLevelValue({ intensity: 80, pan: 10 })).toEqual({ intensity: 80, pan: 10 });
    expect(levelsSummary({ front: 80, cyc: { color: "#ff0000" }, s: { intensity: 5 } })).toBe("front 80 · cyc · s 5");
  });

  it("labels groups first, then fixtures with their channel", () => {
    expect(targetOptions(rig).map((o) => o.label)).toEqual(["Everything (all)", "1 · Front (f1)", "led", "s1"]);
  });

  it("patches new fixtures after the last one", () => {
    expect(parseAddress("2/101")).toEqual([2, 101]);
    expect(parseAddress(5)).toEqual([1, 5]);
    expect(parseAddress("x")).toBeNull();
    expect(nextAddress(rig, "dimmer")).toBe("2/9"); // after the 8-channel spot in universe 2
    expect(nextAddress({ fixtures: [{ id: "a", type: "rgb", address: "1/511" }] }, "rgb")).toBe("2/1");
    expect(newFixture(rig)).toEqual({ id: "f2", type: "spot", address: "2/9", channel: 2 });
    expect(newFixture({})).toEqual({ id: "f1", address: "1/1" });
  });
});
