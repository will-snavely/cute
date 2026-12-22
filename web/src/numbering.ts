// Best-effort cue numbers for new cues, in the spirit of QLab and lighting
// consoles: a cue added at the end gets the last number + 1, and a cue added
// between two numbered cues gets the first free number between them, using
// decimals only when it has to (between 1 and 2 → 1.1; between 1 and 1.1 →
// 1.01). Numbers stay unique across the show, as QLab requires.

import { flatten } from "./tree";
import type { Show } from "./types";

const MAX_DECIMALS = 3;
const NUMERIC = /^\d+(\.\d+)?$/;

/** A cue number's value, if it's a plain decimal number ("12", "1.5"); null for "A", "12a" or none. */
export function numericValue(number: unknown): number | null {
  if (typeof number !== "string" && typeof number !== "number") return null;
  const text = String(number).trim();
  return NUMERIC.test(text) ? Number(text) : null;
}

/** How a number is compared for uniqueness: "1.10", "1.1" and "01.1" are the same cue number. */
function key(number: unknown): string {
  const value = numericValue(number);
  return value === null ? String(number ?? "").trim() : String(value);
}

/**
 * The first free number above `lo` and below `hi` (either may be missing),
 * trying whole numbers, then 1, 2 and 3 decimal places.
 */
export function numberBetween(lo: number | null, hi: number | null, used: ReadonlySet<string>): string | undefined {
  const low = lo ?? 0;
  for (let places = 0; places <= MAX_DECIMALS; places++) {
    const scale = 10 ** places;
    const first = Math.floor(low * scale + 1e-9) + 1;
    for (let step = first; step < first + 10_000; step++) {
      const value = step / scale;
      if (hi !== null && value >= hi - 1e-9) break;
      const candidate = value.toFixed(places);
      if (!used.has(key(candidate))) return candidate;
    }
  }
  return undefined;
}

/** A number for the cue `cueId` in list `listIndex`, from its numbered neighbors; undefined if none fits. */
export function suggestNumber(show: Show, listIndex: number, cueId: string): string | undefined {
  const used = new Set<string>();
  for (const list of show.cue_lists) {
    for (const row of flatten(list.cues)) {
      if (row.cue.id !== cueId && row.cue.number !== undefined && row.cue.number !== "") used.add(key(row.cue.number));
    }
  }
  const rows = flatten(show.cue_lists[listIndex]?.cues ?? []);
  const at = rows.findIndex((r) => r.cue.id === cueId);
  if (at < 0) return undefined;
  let lo: number | null = null;
  for (let i = at - 1; i >= 0 && lo === null; i--) lo = numericValue(rows[i].cue.number);
  let hi: number | null = null;
  for (let i = at + 1; i < rows.length && hi === null; i++) hi = numericValue(rows[i].cue.number);
  if (lo !== null && hi !== null && hi <= lo) hi = null; // out of order: just go past the cue before
  return numberBetween(lo, hi, used);
}
