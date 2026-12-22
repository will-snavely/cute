// Cue colors. QLab 5 has these named colors and nothing else (its docs list
// the names, not their RGB values, so the swatches here are close guesses).
// The show format also allows #rrggbb, which other tools may use; the QLab
// export leaves those out with a warning.

export const QLAB_COLORS: readonly { name: string; hex: string }[] = [
  { name: "red", hex: "#e0413c" },
  { name: "crimson", hex: "#b5172f" },
  { name: "berry", hex: "#a3285a" },
  { name: "hot pink", hex: "#ff4fa3" },
  { name: "magenta", hex: "#d23ad2" },
  { name: "plum", hex: "#7f3d7a" },
  { name: "purple", hex: "#8e48cc" },
  { name: "lavender", hex: "#b59ce8" },
  { name: "indigo", hex: "#4b3fb5" },
  { name: "midnight", hex: "#27356b" },
  { name: "blue", hex: "#2f6fdb" },
  { name: "sky blue", hex: "#6cb8f0" },
  { name: "cyan", hex: "#1fb8c9" },
  { name: "forest", hex: "#2e6b34" },
  { name: "green", hex: "#3cae4f" },
  { name: "olive", hex: "#848c2c" },
  { name: "yellow", hex: "#f2d33c" },
  { name: "peach", hex: "#f6b58c" },
  { name: "orange", hex: "#f28c28" },
  { name: "gray", hex: "#8a8f98" },
];

const HEX = /^#[0-9a-f]{6}$/i;

/** "Sky_Blue" → "sky blue": how the QLab export reads names too. */
export function normalizeColorName(value: string): string {
  return value.toLowerCase().replace(/[_-]/g, " ").split(/\s+/).filter(Boolean).join(" ");
}

export function namedColor(value: string): { name: string; hex: string } | undefined {
  const name = normalizeColorName(value);
  return QLAB_COLORS.find((c) => c.name === name);
}

/** A CSS color for showing a cue's color, or null for none / one we can't show. */
export function cssColor(value: unknown): string | null {
  if (typeof value !== "string" || !value.trim()) return null;
  if (HEX.test(value.trim())) return value.trim();
  return namedColor(value)?.hex ?? null;
}

export const isHexColor = (value: string) => HEX.test(value.trim());
