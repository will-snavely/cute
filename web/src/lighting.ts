// The rig and light-cue levels, as the editors need them. Mirrors
// src/cute/model/lighting.py and src/cute/lighting.py (keep BUILTIN_TYPES in step).

export interface FixtureType {
  id: string;
  name?: string;
  channels: string[];
}
export interface Fixture {
  id: string;
  name?: string;
  type?: string;
  address?: string | number;
  channel?: number;
}
export interface FixtureGroup {
  id: string;
  name?: string;
  fixtures?: string[];
}
export interface Rig {
  fixture_types?: FixtureType[];
  fixtures?: Fixture[];
  groups?: FixtureGroup[];
}

export type Attributes = { [attribute: string]: number | string };
export type LevelValue = number | Attributes;
export type Levels = { [target: string]: LevelValue };

export const BUILTIN_TYPES: { [id: string]: string[] } = {
  dimmer: ["intensity"],
  rgb: ["red", "green", "blue"],
  rgbw: ["red", "green", "blue", "white"],
  rgba: ["red", "green", "blue", "amber"],
  drgb: ["intensity", "red", "green", "blue"],
  drgbw: ["intensity", "red", "green", "blue", "white"],
};

const COLOR = ["red", "green", "blue"];
const CMY = ["cyan", "magenta", "yellow"];
const DIMMED = ["red", "green", "blue", "white", "amber", "uv", "lime", "cyan_led"];

export function typeIds(rig: Rig): string[] {
  return [...Object.keys(BUILTIN_TYPES), ...(rig.fixture_types ?? []).map((t) => t.id)];
}

export function channelsOf(rig: Rig, fixture: Fixture): string[] {
  const type = fixture.type ?? "dimmer";
  return BUILTIN_TYPES[type] ?? rig.fixture_types?.find((t) => t.id === type)?.channels ?? [];
}

/** The fixtures a fixture or group id names. */
export function resolve(rig: Rig, target: string): Fixture[] {
  const fixtures = rig.fixtures ?? [];
  const fixture = fixtures.find((f) => f.id === target);
  if (fixture) return [fixture];
  const group = rig.groups?.find((g) => g.id === target);
  return (group?.fixtures ?? []).map((id) => fixtures.find((f) => f.id === id)).filter((f): f is Fixture => !!f);
}

export function supports(rig: Rig, fixture: Fixture, attribute: string): boolean {
  const channels = channelsOf(rig, fixture);
  if (channels.includes(attribute)) return true;
  if (attribute === "intensity") return channels.some((c) => DIMMED.includes(c));
  if (attribute === "color") return COLOR.every((c) => channels.includes(c)) || CMY.every((c) => channels.includes(c));
  return false;
}

/** Attributes beyond intensity and color that any of the target's fixtures has (no _fine channels). */
export function extraAttributes(rig: Rig, target: string): string[] {
  const fixtures = resolve(rig, target);
  const hasColor = fixtures.some((f) => supports(rig, f, "color"));
  const out: string[] = [];
  for (const f of fixtures) {
    for (const c of channelsOf(rig, f)) {
      if (c === "intensity" || c.endsWith("_fine") || out.includes(c)) continue;
      if (hasColor && (COLOR.includes(c) || CMY.includes(c))) continue;
      out.push(c);
    }
  }
  return out;
}

export interface TargetOption {
  id: string;
  label: string;
  kind: "group" | "fixture";
}

/** Groups, then fixtures, labelled for a picker. */
export function targetOptions(rig: Rig): TargetOption[] {
  return [
    ...(rig.groups ?? []).map((g) => ({ id: g.id, label: g.name ? `${g.name} (${g.id})` : g.id, kind: "group" as const })),
    ...(rig.fixtures ?? []).map((f) => ({
      id: f.id,
      label: `${f.channel != null ? `${f.channel} · ` : ""}${f.name ? `${f.name} (${f.id})` : f.id}`,
      kind: "fixture" as const,
    })),
  ];
}

/** A level value as attributes (a bare number is an intensity). */
export function attributesOf(value: LevelValue | undefined): Attributes {
  if (value === undefined) return {};
  return typeof value === "object" && value !== null ? { ...value } : { intensity: value };
}

/** Attributes back to a level value: just an intensity is written as a number. */
export function toLevelValue(attributes: Attributes): LevelValue {
  const keys = Object.keys(attributes);
  if (keys.length === 1 && keys[0] === "intensity" && typeof attributes.intensity === "number") return attributes.intensity;
  return attributes;
}

/** "front 80 · cyc · spots 70": for the cue list. */
export function levelsSummary(levels: unknown): string {
  if (!levels || typeof levels !== "object") return "";
  return Object.entries(levels as Levels)
    .map(([target, value]) => {
      const intensity = attributesOf(value).intensity;
      return typeof intensity === "number" ? `${target} ${intensity}` : target;
    })
    .join(" · ");
}

// --- patching

/** "2/101" or 101 -> [universe, address], or null if unreadable. */
export function parseAddress(address: string | number | undefined): [number, number] | null {
  if (address === undefined || address === "") return null;
  const m = /^\s*(?:(\d+)\s*[/.]\s*)?(\d+)\s*$/.exec(String(address));
  return m ? [Number(m[1] ?? 1), Number(m[2])] : null;
}

/** Where a new fixture of `type` could go: just after the last patched fixture, in its universe. */
export function nextAddress(rig: Rig, type: string): string {
  const size = (BUILTIN_TYPES[type] ?? rig.fixture_types?.find((t) => t.id === type)?.channels ?? ["x"]).length;
  let universe = 1;
  let next = 1;
  for (const f of rig.fixtures ?? []) {
    const a = parseAddress(f.address);
    if (!a) continue;
    const end = a[1] + channelsOf(rig, f).length;
    if (a[0] > universe || (a[0] === universe && end > next)) [universe, next] = [a[0], end];
  }
  if (next + size - 1 > 512) [universe, next] = [universe + 1, 1];
  return `${universe}/${next}`;
}

/** An id not used by any fixture or group: prefix + the first free number. */
export function freeId(rig: Rig, prefix: string): string {
  const used = new Set([...(rig.fixtures ?? []).map((f) => f.id), ...(rig.groups ?? []).map((g) => g.id)]);
  for (let n = 1; ; n++) if (!used.has(`${prefix}${n}`)) return `${prefix}${n}`;
}

export function newFixture(rig: Rig): Fixture {
  const fixtures = rig.fixtures ?? [];
  const last = fixtures[fixtures.length - 1];
  const type = last?.type ?? "dimmer";
  const channels = fixtures.map((f) => f.channel).filter((c): c is number => typeof c === "number");
  return {
    id: freeId(rig, "f"),
    ...(type !== "dimmer" ? { type } : {}),
    address: nextAddress(rig, type),
    ...(channels.length ? { channel: Math.max(...channels) + 1 } : {}),
  };
}

export function hexOf(value: unknown): string {
  return typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value) ? value.toLowerCase() : "#ffffff";
}
