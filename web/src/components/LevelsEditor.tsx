import {
  attributesOf,
  extraAttributes,
  hexOf,
  targetOptions,
  toLevelValue,
  type Attributes,
  type Levels,
  type Rig,
} from "../lighting";

interface Props {
  value: unknown;
  rig: Rig;
  onChange: (levels: Levels | undefined) => void;
  /** Opens the rig, for when there's nothing to pick from. */
  onEditRig?: () => void;
}

/** A light cue's levels: one row per fixture or group, with intensity, color and other attributes. */
export function LevelsEditor({ value, rig, onChange, onEditRig }: Props) {
  const levels: Levels = value && typeof value === "object" ? (value as Levels) : {};
  const options = targetOptions(rig);
  const labelOf = (id: string) => options.find((o) => o.id === id)?.label ?? `${id} (not in the rig)`;
  const unused = options.filter((o) => !(o.id in levels));

  const commit = (next: Levels) => onChange(Object.keys(next).length ? next : undefined);
  const setRow = (target: string, attributes: Attributes) => commit({ ...levels, [target]: toLevelValue(attributes) });
  const removeRow = (target: string) => {
    const next = { ...levels };
    delete next[target];
    commit(next);
  };
  const renameRow = (from: string, to: string) =>
    commit(Object.fromEntries(Object.entries(levels).map(([k, v]) => [k === from ? to : k, v])));

  if (options.length === 0 && Object.keys(levels).length === 0) {
    return (
      <div className="levels empty-levels">
        <span className="muted">The rig has no fixtures yet.</span>
        {onEditRig && (
          <button type="button" onClick={onEditRig}>
            Set up the rig…
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="levels">
      {Object.entries(levels).map(([target, value]) => {
        const attrs = attributesOf(value);
        const intensity = typeof attrs.intensity === "number" ? attrs.intensity : undefined;
        const extras = extraAttributes(rig, target);
        const set = (key: string, v: number | string | undefined) => {
          const next = { ...attrs };
          if (v === undefined) delete next[key];
          else next[key] = v;
          setRow(target, next);
        };
        const others = Object.keys(attrs).filter((k) => k !== "intensity" && k !== "color");
        const addable = extras.filter((a) => !(a in attrs));
        return (
          <div className="level-row" key={target} role="group" aria-label={`Level for ${labelOf(target)}`}>
            <div className="level-head">
              <select
                aria-label="Fixture or group"
                value={target}
                onChange={(e) => renameRow(target, e.target.value)}
              >
                {!options.some((o) => o.id === target) && <option value={target}>{labelOf(target)}</option>}
                {options
                  .filter((o) => o.id === target || !(o.id in levels))
                  .map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.kind === "group" ? "▦ " : ""}
                      {o.label}
                    </option>
                  ))}
              </select>
              <button type="button" className="icon" aria-label={`Remove ${target}`} title="Remove" onClick={() => removeRow(target)}>
                ×
              </button>
            </div>
            <div className="level-attr">
              <span className="attr-name">intensity</span>
              <input
                type="range"
                min={0}
                max={100}
                value={intensity ?? 0}
                aria-label="Intensity"
                onChange={(e) => set("intensity", Number(e.target.value))}
              />
              <NumberBox
                label="Intensity value"
                value={intensity}
                onChange={(v) => set("intensity", v)}
              />
            </div>
            <div className="level-attr">
              <span className="attr-name">color</span>
              {typeof attrs.color === "string" ? (
                <>
                  <input
                    type="color"
                    aria-label="Color"
                    value={hexOf(attrs.color)}
                    onInput={(e) => set("color", (e.target as HTMLInputElement).value)}
                    onChange={(e) => set("color", e.target.value)}
                  />
                  <code className="muted">{attrs.color}</code>
                  <button type="button" className="icon" aria-label="Clear color" title="Leave the color as it was" onClick={() => set("color", undefined)}>
                    ×
                  </button>
                </>
              ) : (
                <button type="button" className="link" onClick={() => set("color", "#ffffff")}>
                  set color
                </button>
              )}
            </div>
            {others.map((key) => (
              <div className="level-attr" key={key}>
                <span className="attr-name">{key}</span>
                <input
                  type="range"
                  min={0}
                  max={100}
                  value={typeof attrs[key] === "number" ? (attrs[key] as number) : 0}
                  aria-label={key}
                  onChange={(e) => set(key, Number(e.target.value))}
                />
                <NumberBox label={`${key} value`} value={typeof attrs[key] === "number" ? (attrs[key] as number) : undefined} onChange={(v) => set(key, v ?? 0)} />
                <button type="button" className="icon" aria-label={`Clear ${key}`} title="Leave it as it was" onClick={() => set(key, undefined)}>
                  ×
                </button>
              </div>
            ))}
            {addable.length > 0 && (
              <select
                className="add-attr"
                aria-label="Add an attribute"
                value=""
                onChange={(e) => e.target.value && set(e.target.value, 50)}
              >
                <option value="">+ attribute…</option>
                {addable.map((a) => (
                  <option key={a} value={a}>
                    {a}
                  </option>
                ))}
              </select>
            )}
          </div>
        );
      })}
      {unused.length > 0 && (
        <select
          className="add-level"
          aria-label="Add a fixture or group"
          value=""
          onChange={(e) => e.target.value && setRow(e.target.value, { intensity: 100 })}
        >
          <option value="">+ fixture or group…</option>
          {unused.map((o) => (
            <option key={o.id} value={o.id}>
              {o.kind === "group" ? "▦ " : ""}
              {o.label}
            </option>
          ))}
        </select>
      )}
    </div>
  );
}

/** A 0-100 number box; empty means unset. */
function NumberBox({ label, value, onChange }: { label: string; value: number | undefined; onChange: (v: number | undefined) => void }) {
  return (
    <input
      type="number"
      className="num"
      min={0}
      max={100}
      aria-label={label}
      value={value ?? ""}
      onChange={(e) => {
        const text = e.target.value;
        if (text === "") return onChange(undefined);
        const n = Number(text);
        if (Number.isFinite(n)) onChange(Math.max(0, Math.min(100, n)));
      }}
    />
  );
}
