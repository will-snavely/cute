# cutey design

## Shape

One canonical **show model** in the middle; **adapters** convert between it
and each tool or format (QLab, Eos, Show Cue Systems, CSV, ...).

- Conversions can lose information. Each adapter will declare what it
  supports, and an export returns warnings for whatever it had to drop.
- Any model object may carry vendor data under keys starting with `x-`
  (`x-qlab`, `x-eos`). The core ignores them and keeps them through load and
  save, so adapters can store things like a tool's own cue ids and update
  existing cues on re-export instead of duplicating them. Any other unknown
  key is an error, so typos are caught.

## Decisions so far

- **Python + pydantic.** One set of classes gives the Python API, validation
  and a JSON Schema for editors.
- **YAML or JSON files** with a `cutey: 1` format version at the top.
- **Ids vs numbers.** Every cue and cue list has a stable `id`; references
  between cues (`target`) always use ids. `number` is the label the operator
  sees, a string that can change freely. If no id is given, a UUID is made,
  so give ids to anything referenced or exported repeatedly.
- **Cue numbers are strings.** The loaders keep the original text of
  unquoted numbers, so `number: 1.10` stays `"1.10"`, not `"1.1"`.
- **Durations** are seconds. Files may also write `500ms`, `5s`, `2m` or
  `1:23.5`. Written back out as plain seconds.
- **Show-wide checks** (unique ids, unique cue numbers, targets that exist)
  run when a show is loaded or built. `Show.problems()` re-runs them after an
  in-place edit.
- **Saved files leave out default values**, except `type` and `id` on cues,
  `id` on cue lists and `cutey` on the show.

## Planned

- **Units.** Audio levels in dB with `-inf`; light levels 0-100.
- **Outputs.** Logical outputs (part of the show design) kept apart from
  the physical patch (part of the venue), so a tour swaps only the patch.
  Audio cues route file channels to outputs through a level matrix.
- **Fades** are their own cue that targets another cue (QLab's model).
  Adapters for tools that build fades into the faded cue can fold them in.
- **Lighting** stays open to many setups. A `light` cue has three
  independent, optional parts:
  - `console`: zero or more triggers for external consoles
    (`{system: eos, cue: "47", list: 1}`).
  - `levels`: the state itself, written at whatever level of detail suits:
    a fixture with attributes (intensity, color, pan, ...), a group, a console
    channel, or raw DMX (`{dmx: "1/101", value: 255}`) as an escape hatch.
  - `times`: up, down, delay, follow.

  A **rig** section defines fixtures and groups with their DMX patch, like
  the audio outputs/patch split, so a new venue only changes the patch.
  Fixture types may later come from Open Fixture Library or GDTF. Console
  behavior (tracking vs. cue-only, block, assert) gets optional fields when
  a console exporter needs them. Each exporter uses the parts it can and
  warns about the rest.
- **QLab adapter** builds a list of operations (create cue, set property),
  then renders it as live OSC to a Mac on the network, or as an AppleScript
  file to run there. QLab's workspace file format is undocumented: avoid.

## Stages

0. Core model, basic cues (memo, wait, group, start, stop, pause), YAML/JSON,
   schema, validation, CLI. **Done.**
1. Audio: audio and fade cues, outputs and patch, QLab exporter.
2. Lighting: console triggers, then levels, then Eos export.
3. Video: surfaces, geometry, video cues.
4. More targets. Candidates: ETC Eos (ASCII/CSV import, OSC; testable on
   Windows with Eos Nomad), USITT ASCII, grandMA3, QLC+, Show Cue Systems
   (XML, Windows), Linux Show Player (JSON), and paperwork (CSV, PDF/HTML
   cue sheets).

Round trips (importing from a tool back into the model) are out of scope for
now. Stable ids and `x-` extensions keep that possible later; exporters
should record the tool's own ids under their extension key where they can.
