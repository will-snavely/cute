import { isHexColor, namedColor, normalizeColorName, QLAB_COLORS } from "../colors";

/** QLab's named colors as swatches, a custom #rrggbb, or none. */
export function ColorInput({ value, onChange }: { value: unknown; onChange: (value: string | undefined) => void }) {
  const current = typeof value === "string" ? value.trim() : "";
  const named = current ? namedColor(current) : undefined;
  const hex = current && isHexColor(current) ? current.toLowerCase() : "";
  const unknown = current && !named && !hex && normalizeColorName(current) !== "none";
  return (
    <span className="color-input">
      <span className="swatches" role="radiogroup" aria-label="Cue color">
        <button
          type="button"
          className={`swatch none${!current ? " selected" : ""}`}
          role="radio"
          aria-checked={!current}
          aria-label="No color"
          title="No color"
          onClick={() => onChange(undefined)}
        />
        {QLAB_COLORS.map((c) => (
          <button
            key={c.name}
            type="button"
            className={`swatch${named?.name === c.name ? " selected" : ""}`}
            style={{ background: c.hex }}
            role="radio"
            aria-checked={named?.name === c.name}
            aria-label={c.name}
            title={c.name}
            onClick={() => onChange(c.name)}
          />
        ))}
        <label className={`swatch custom${hex ? " selected" : ""}`} title="Custom color (#rrggbb)" style={hex ? { background: hex } : undefined}>
          <input
            type="color"
            aria-label="Custom color"
            value={hex || "#888888"}
            onChange={(e) => onChange(e.target.value)}
          />
        </label>
      </span>
      <span className="color-caption">
        {named ? (
          named.name
        ) : hex ? (
          <span className="warning-text">{hex}: custom colors don't carry over to QLab, which only has the named ones</span>
        ) : unknown ? (
          <span className="warning-text">
            “{current}” isn't one of QLab's colors; pick one above
          </span>
        ) : (
          <span className="muted">No color</span>
        )}
      </span>
    </span>
  );
}
