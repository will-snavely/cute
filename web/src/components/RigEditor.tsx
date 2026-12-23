import { useEffect, useState } from "react";
import { BUILTIN_TYPES, channelsOf, freeId, newFixture, typeIds, type Fixture, type FixtureGroup, type FixtureType, type Rig } from "../lighting";
import type { ApiIssue } from "../types";

interface Props {
  rig: Rig;
  onChange: (rig: Rig) => void;
  issues?: ApiIssue[];
}

/** Fixtures and their patch, groups, and custom fixture types. */
export function RigEditor({ rig, onChange, issues = [] }: Props) {
  const fixtures = rig.fixtures ?? [];
  const groups = rig.groups ?? [];
  const types = rig.fixture_types ?? [];

  const update = (patch: Partial<Rig>) => onChange({ ...rig, ...patch });
  const setFixture = (i: number, patch: Partial<Fixture>) =>
    update({ fixtures: fixtures.map((f, j) => (j === i ? clean({ ...f, ...patch }) : f)) });
  const setGroup = (i: number, patch: Partial<FixtureGroup>) =>
    update({ groups: groups.map((g, j) => (j === i ? clean({ ...g, ...patch }) : g)) });
  const setType = (i: number, patch: Partial<FixtureType>) =>
    update({ fixture_types: types.map((t, j) => (j === i ? clean({ ...t, ...patch }) : t)) });

  /** Rename a fixture and follow it in groups. (Light cues that name it need changing by hand.) */
  const renameFixture = (i: number, id: string) => {
    const old = fixtures[i].id;
    onChange({
      ...rig,
      fixtures: fixtures.map((f, j) => (j === i ? { ...f, id } : f)),
      groups: groups.map((g) => ({ ...g, fixtures: (g.fixtures ?? []).map((x) => (x === old ? id : x)) })),
    });
  };
  const removeFixture = (i: number) => {
    const id = fixtures[i].id;
    onChange({
      ...rig,
      fixtures: fixtures.filter((_, j) => j !== i),
      groups: groups.map((g) => ({ ...g, fixtures: (g.fixtures ?? []).filter((x) => x !== id) })),
    });
  };

  return (
    <div className="rig">
      {issues.length > 0 && (
        <ul className="issues">
          {issues.map((issue, i) => (
            <li key={i} className="error">
              {issue.message}
            </li>
          ))}
        </ul>
      )}

      <section>
        <h3>Fixtures</h3>
        {fixtures.length > 0 && (
          <table className="rig-table">
            <colgroup>
              <col className="col-ch" />
              <col className="col-id" />
              <col />
              <col className="col-type" />
              <col className="col-addr" />
              <col className="col-x" />
            </colgroup>
            <thead>
              <tr>
                <th title="Console channel">Ch</th>
                <th>Id</th>
                <th>Name</th>
                <th>Type</th>
                <th title="Universe/address">Address</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {fixtures.map((f, i) => (
                <tr key={i}>
                  <td>
                    <Cell
                      label={`Channel of ${f.id}`}
                      className="narrow"
                      value={f.channel != null ? String(f.channel) : ""}
                      onCommit={(v) => setFixture(i, { channel: /^\d+$/.test(v) ? Number(v) : undefined })}
                    />
                  </td>
                  <td>
                    <Cell label={`Id of ${f.id}`} value={f.id} onCommit={(v) => v && renameFixture(i, v)} />
                  </td>
                  <td>
                    <Cell label={`Name of ${f.id}`} value={f.name ?? ""} onCommit={(v) => setFixture(i, { name: v })} />
                  </td>
                  <td>
                    <select
                      aria-label={`Type of ${f.id}`}
                      value={f.type ?? "dimmer"}
                      onChange={(e) => setFixture(i, { type: e.target.value === "dimmer" ? undefined : e.target.value })}
                    >
                      {[...new Set([...typeIds(rig), f.type ?? "dimmer"])].map((t) => (
                        <option key={t} value={t}>
                          {t}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <Cell
                      label={`Address of ${f.id}`}
                      className="narrow"
                      value={f.address != null ? String(f.address) : ""}
                      placeholder="—"
                      onCommit={(v) => setFixture(i, { address: v || undefined })}
                    />
                  </td>
                  <td>
                    <button type="button" className="icon" aria-label={`Remove fixture ${f.id}`} onClick={() => removeFixture(i)}>
                      ×
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <button type="button" onClick={() => update({ fixtures: [...fixtures, newFixture(rig)] })}>
          + Fixture
        </button>
        <p className="muted small">
          Addresses are universe/address, e.g. 1/101. A new fixture copies the last one's type and goes after it in the patch.
        </p>
      </section>

      <section>
        <h3>Groups</h3>
        {groups.map((g, i) => (
          <div className="rig-group" key={i} role="group" aria-label={`Group ${g.id}`}>
            <div className="rig-group-head">
              <Cell label={`Id of group ${g.id}`} className="narrow" value={g.id} onCommit={(v) => v && setGroup(i, { id: v })} />
              <Cell label={`Name of group ${g.id}`} value={g.name ?? ""} placeholder="Name" onCommit={(v) => setGroup(i, { name: v })} />
              <button
                type="button"
                className="icon"
                aria-label={`Remove group ${g.id}`}
                onClick={() => update({ groups: groups.filter((_, j) => j !== i) })}
              >
                ×
              </button>
            </div>
            <div className="chips">
              {fixtures.map((f) => {
                const on = (g.fixtures ?? []).includes(f.id);
                return (
                  <label key={f.id} className={`chip${on ? " on" : ""}`}>
                    <input
                      type="checkbox"
                      checked={on}
                      onChange={() =>
                        setGroup(i, {
                          // Keep the rig's order.
                          fixtures: fixtures.map((x) => x.id).filter((id) => (id === f.id ? !on : (g.fixtures ?? []).includes(id))),
                        })
                      }
                    />
                    {f.name || f.id}
                  </label>
                );
              })}
            </div>
          </div>
        ))}
        <button type="button" onClick={() => update({ groups: [...groups, { id: freeId(rig, "g"), fixtures: [] }] })}>
          + Group
        </button>
      </section>

      <section>
        <h3>Fixture types</h3>
        <p className="muted small">
          Built in: {Object.entries(BUILTIN_TYPES).map(([id, ch]) => `${id} (${ch.join(", ")})`).join("; ")}. Add your own with
          channels in DMX order, e.g. <code>intensity, pan, pan_fine, tilt, tilt_fine, zoom</code>.
        </p>
        {types.map((t, i) => (
          <div className="rig-type" key={i} role="group" aria-label={`Fixture type ${t.id}`}>
            <Cell label={`Id of type ${t.id}`} className="narrow" value={t.id} onCommit={(v) => v && setType(i, { id: v })} />
            <Cell
              label={`Channels of ${t.id}`}
              value={t.channels.join(", ")}
              placeholder="intensity, pan, tilt"
              onCommit={(v) => setType(i, { channels: v.split(/[\s,]+/).filter(Boolean) })}
            />
            <span className="muted small">{t.channels.length} ch</span>
            <button
              type="button"
              className="icon"
              aria-label={`Remove type ${t.id}`}
              onClick={() => update({ fixture_types: types.filter((_, j) => j !== i) })}
            >
              ×
            </button>
          </div>
        ))}
        <button
          type="button"
          onClick={() => {
            const ids = new Set(typeIds(rig));
            let n = 1;
            while (ids.has(`type${n}`)) n++;
            update({ fixture_types: [...types, { id: `type${n}`, channels: ["intensity"] }] });
          }}
        >
          + Fixture type
        </button>
      </section>

      {fixtures.length > 0 && <PatchSummary rig={rig} />}
    </div>
  );
}

/** How many channels each universe uses. */
function PatchSummary({ rig }: { rig: Rig }) {
  const used = new Map<string, number>();
  for (const f of rig.fixtures ?? []) {
    const universe = f.address == null ? "unpatched" : String(f.address).includes("/") ? `universe ${String(f.address).split("/")[0]}` : "universe 1";
    used.set(universe, (used.get(universe) ?? 0) + channelsOf(rig, f).length);
  }
  return (
    <p className="muted small">
      {[...used].map(([u, n]) => `${u}: ${n} channels`).join(" · ")}
    </p>
  );
}

/** Drop empty strings and undefined so the YAML stays tidy. */
function clean<T extends object>(obj: T): T {
  return Object.fromEntries(Object.entries(obj).filter(([, v]) => v !== undefined && v !== "")) as T;
}

/** A text cell that commits on blur or Enter, so ids aren't renamed on every keystroke. */
function Cell({
  label,
  value,
  onCommit,
  placeholder,
  className,
}: {
  label: string;
  value: string;
  onCommit: (value: string) => void;
  placeholder?: string;
  className?: string;
}) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  const commit = () => {
    if (draft.trim() !== value) onCommit(draft.trim());
  };
  return (
    <input
      type="text"
      aria-label={label}
      className={className}
      value={draft}
      placeholder={placeholder}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
    />
  );
}
