# cute design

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
- **YAML or JSON files** with a `cute: 1` format version at the top.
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
  `id` on cue lists and `cute` on the show.

## How cues start

A cue starts when the operator GOes on it, when the cue before it continues
into it, or when any of its triggers fires. [RUNTIME.md](RUNTIME.md) gives
the exact rules a player follows (timing, the playhead, groups, fades).

- **`continue`** links a cue to the next one in the same list or group:
  - `auto_continue`: the next cue starts `post_wait` seconds after this
    one **starts** (a lighting console's follow time).
  - `auto_follow`: the next cue starts `post_wait` seconds after this one
    **ends** (a console's hang time).
- **`triggers`** is a list; any one firing starts the cue. Types:
  `hotkey` (`key: shift+t`, normalized), `midi` (message, channel, and a
  number / `any` / `{min, max}` match per value), `timecode`
  (`HH:MM:SS:FF`, using the cue list's `timecode` settings), `wall_clock`
  (time of day and optional days), `osc` (address), and `cue` (another
  cue's `start` or `end`, plus an offset; any two cues, not only neighbors).
- A trigger only starts its cue. Stopping or pausing is done by stop and
  pause cues. Firing a triggered cue doesn't move the playhead.
- **`retrigger`**: what a running cue does when started again: `none`,
  `restart`, `stop`, `pause`, `fade_and_stop`, `devamp`. The tool's
  default if omitted.
- **Checks.** Errors: cue triggers on unknown cues or on themselves;
  timecode triggers in a list without timecode settings, or with more
  frames than its fps allows. Warnings (`Show.warnings()`, shown by
  `cute validate`): cues that start each other in a loop through
  continue modes and cue triggers.
- The QLab exporter doesn't export triggers, retrigger or timecode
  settings yet; it warns about them. Their AppleScript names still need
  confirming on a Mac.

## Cue colors

`color` is a name or `#rrggbb`. QLab 5 only has 20 named colors (berry,
blue, crimson, cyan, forest, gray, green, hot pink, indigo, lavender,
magenta, midnight, olive, orange, peach, plum, purple, red, sky blue,
yellow; from its OSC dictionary, which says others "may also be valid").
The exporter sends those names (read loosely: `Sky_Blue` → `sky blue`) and
leaves anything else out with a warning, so the script can't fail on an
unknown color. The web app offers them as swatches (their RGB values are
guesses: QLab doesn't publish them), plus a custom `#rrggbb` for other
tools, and shows each cue's color as a stripe in the list.

## Naming cues in messages

Errors and warnings name the cue they're about by what it has, so people
can find it: `cue 12 "Rain"`, then `cue 12`, then `audio cue "Rain"`, and
only then its id (`CueBase.label()`, `cue_label()`). A cue in a file that
doesn't validate has no model yet; `cute.locate` walks the data alongside
the pydantic error path to find it, falling back to its place
(`wait cue (4th in list 'Main')`), and to the data path for errors outside
cues. The CLI, the API (`cue_id` plus a `cue` name on every issue) and the
QLab exporter's warnings (`PlanWarning`) all use it. The web app names
cues as its list shows them (`12 · Rain`, else `audio cue, #4 in Main`)
and links each problem or export warning to its cue.

## Audio

- **Levels** are dB, `-inf` for silence. Files may write `-6`, `"-6dB"` or
  `"-inf"`. Anything above +24 dB is rejected, which catches levels written
  as percentages.
- **Routing has three layers:** file channels → (the cue's matrix) →
  logical outputs → (device routes) → device channels.
  - `audio.outputs` are logical outputs with named channels (`mains: [L, R]`)
    and belong to the show's design. A channel is `mains.L`; a one-channel
    output is just its id.
  - `audio.devices` map outputs to physical device channels and belong to
    the venue. A later option will load them from a separate venue file.
- **Sends.** A cue's `outputs` maps output id → send. A send is a level
  (`mains: -6`) or a level plus an explicit matrix
  (`matrix: {L: {1: 0}, R: {2: 0}}`, i.e. output channel ← {file channel: dB}).
  With no matrix, the default is: mono goes to every channel, several
  channels into one are summed at -3 dB, otherwise channels pair up in order.
  A cue with no `outputs` leaves routing to the tool's default.
- **The default needs the file's channel count.** Give `file_channels` on
  the cue, or exporters will read it from the file.
- **Fades** are their own cue that targets an audio or group cue (QLab's
  model). Only what a fade gives changes; leave a level out to leave it alone.
  Adapters for tools that build fades into the faded cue can fold them in.
- `cute validate` warns about media files that are missing.

## Video

- **Stages and displays** mirror audio outputs and devices. `video.stages`
  are logical canvases with a pixel size (the design). `video.displays`
  are physical outputs, each showing a stage or a `region` of it (the
  venue), so a wide cyc is one stage split across two projectors.
- **`video` and `image` cues** share the visual fields: `stage` (the
  first stage if omitted), `layer` (0-1000, higher on top), `opacity`
  (0-100), `fit` (`fit` | `fill` | `stretch` | `none`), `position`,
  `scale` (one number or `{x, y}`, applied after fit) and `rotation`
  (degrees clockwise).
- **Coordinates are screen-style:** pixels, x right, y down. `position`
  is the offset of the media's center from the stage's center; a region
  is a rectangle from the stage's top-left.
- Video cues also have everything an audio cue plays with (trim, loop,
  rate, level, `outputs`), plus `hold_last_frame`. Images have an
  optional `duration` (until stopped if omitted). `fade_in`/`fade_out`
  are on every media cue.
- **Fades** gain `opacity`, `position`, `scale` and `rotation`. Sound
  fields need a target with sound, picture fields a target with a
  picture; groups accept both.
- **QLab:** both cue types become QLab video cues. Each stage is a QLab
  stage named by `x-qlab: {stage: ...}` or its id; stages can't be
  configured by script, so the setup sheet lists them with their
  displays. The exporter converts opacity to 0-1 and flips y (QLab's
  points up). It can't set a video cue's rotation or an image's duration
  by script yet, and warns about both. `examples/qlab-video-test/` has a
  checklist.

## Media files

Media cues (audio now, video later) share `file`, `source` and `sha256`:

- `file` is a path relative to the show file. `source` says where to
  download it from. At least one is required. A source is one of:
  - an http(s) URL;
  - `{google_drive_file: <id>, name: <name>}`: a Drive file by id. The
    name (or the cue's `file`) is required, since the local path must be
    known without asking Drive;
  - `{folder: <name>, name: <path>}`: a file found by name (or
    `sub/name`) in one of the show's `media_folders`, which map short
    names to `{google_drive_folder: <id>}`. Two Drive items with the same
    name are an error rather than a guess.
- With only a `source`, the file lives at `<media_dir>/<name from the
  URL>`. `media_dir` is a show-level setting, default `media`. That path is
  worked out when needed, never written into the show file. An explicit
  `file` always wins.
- Playback is always from the local copy; tools like QLab can't play from
  a URL, and a show shouldn't depend on the network.
- Two cues may share a path only if they agree on its source (and on
  `sha256`, if both give one). Otherwise validation fails and asks for an
  explicit `file`, so adding a cue never silently moves another's media.
- `cute media fetch show.yaml` downloads what's missing, once per file.
  Files already present are checked against `sha256` when given and are
  never overwritten without `--force`. A download that doesn't match its
  `sha256` is discarded. Downloads without a `sha256` print their hash so
  it can be pasted in to pin that version.
- **Google Drive.** Drive reports each file's checksums, so fetch verifies
  downloads against them, flags a local file that no longer matches the
  Drive copy (changed in Drive or locally), and refuses to download a file
  whose Drive checksum differs from a pinned `sha256`.
- **Signing in** (`cute drive login`, `src/cute/google_auth.py`) uses
  the user's own Google Cloud OAuth client ("Desktop app"), with
  read-only Drive access. The command-line tool can't share the hosted web
  app's narrow `drive.file` permission, which only covers files that app
  picked or created. For a personal account the project can stay in
  Testing, which needs no Google verification but expires sign-ins
  weekly. `src/cute/drive.py` talks to the Drive REST API directly; the
  Google libraries are only needed for signing in (`pip install
  'cute[drive]'`).

## Web app

- Hosted. Shows are YAML files in the user's own Google Drive, opened and
  saved from the browser with Google's file picker and the narrow
  `drive.file` permission, so the server stores no user data and never
  sees media or tokens. Local files (open, download) work too, and are all
  there is when the server has no Google settings.
- Media stays in Drive; cues refer to it by file id or by folder + name.
  The show computer gets local copies with `cute drive login` and
  `cute media fetch`.
- **Two ways to run the Python side**, chosen at build time:
  - `cute serve` (default build): the FastAPI app below.
  - Static hosting (`VITE_BACKEND=pyodide`, `npm run build:pages`; GitHub
    Pages via `.github/workflows/pages.yml`): the library runs in the
    browser on Pyodide, in a Web Worker (`web/src/py/worker.ts`). The
    worker loads Pyodide and its pydantic/PyYAML from the jsDelivr CDN
    (pinned version), and the cute wheel from the site (`py/`, with a
    content hash in the URL). Google settings come from `VITE_GOOGLE_*`
    at build time.
  - Both call the same framework-free functions in
    `src/cute/web/service.py` (`service.call(name, json)` for the worker),
    so behavior can't drift. Importing it must not pull in FastAPI (tested).
- **Backend** (`src/cute/web/app.py`, `cute serve`): a stateless FastAPI
  app over `service.py`. The browser sends the whole show with each call.
  - `GET /api/config`: Google client id, API key and app id, from
    `CUTE_GOOGLE_CLIENT_ID`, `CUTE_GOOGLE_API_KEY`, `CUTE_GOOGLE_APP_ID`.
  - `GET /api/schema`: the show JSON Schema, which drives the inspector.
  - `POST /api/check`: errors and warnings, each with the `cue_id` and
    `field` it's about and the `path` in the data. Show-wide checks are
    deferred (`DEFER_CHECKS`, `Show.issues()`), so a show with a broken
    reference still reads and its problems point at their cues. Pydantic
    locations are mapped to data paths by walking the data and dropping
    union tags.
  - `POST /api/parse`: file text to show; also returns the raw data so a
    file with errors can still be opened and fixed.
  - `POST /api/format`: show to YAML/JSON text (as-is if it doesn't validate).
  - `POST /api/export/qlab`: script, file name, setup sheet, warnings; 422
    with the errors if the show has problems.
  - Serves the built frontend from `src/cute/web/static/`.
- **Frontend** (`web/`, React + TypeScript + Vite; builds into the package):
  - The editor keeps the show as loose JSON and lets the server validate
    (debounced), so a half-typed value is never lost or rewritten.
  - The frontend makes ids (`crypto.randomUUID()`) for new cues and lists.
  - New cues are numbered (`numbering.ts`, toggle "Number new cues"): the
    first free number between the nearest numbered cues before and after
    (in display order, groups included; lettered numbers like "A" are
    skipped), whole numbers first, then 1, 2, 3 decimals. At the end:
    last + 1; between 1 and 2: 1.1; between 1 and 1.1: 1.01. Unique across
    the show, as QLab requires; left blank if nothing fits.
  - **Media folder on this computer** (`media.ts`): the user links the
    folder holding the show's media; it stands for the show's `media_dir`.
    A file picked from it (Browse… on a cue's file field, filtered by cue
    type) is saved as `<media_dir>/<path in folder>`, relative to the show
    file; an empty cue name becomes the file name. Linking a folder when the
    show has no `media_dir` sets it to the folder's name (assuming it sits
    next to the show file). With a folder linked, cue files not in it are
    marked. Chrome/Edge use the File System Access API and remember the
    folder (IndexedDB; reconnecting needs a click); other browsers use a
    folder `<input>` each session. Only names and sizes are read; nothing
    is uploaded.
  - `tree.ts`: pure cue-tree operations (insert, move, indent into the
    group above, outdent, flatten, `moveTo` for drag and drop).
  - Top bar: a menu bar (`MenuBar.tsx`, built on `ContextMenu`): **File**
    (new, open file / from Drive, save Ctrl+S, save to Drive, download
    YAML / JSON, export), **Edit** (the selected cue's right-click actions),
    **Show** (show settings, rig, media folder, new list, list settings,
    delete list). Then the title and save status; on the right, Save when
    a Drive file has unsaved changes, and the Google sign-in.
  - Side pane (`SidePane.tsx`): one width whatever it shows (cue, list,
    show settings, rig), 440px by default. Drag its left edge to resize
    (280px up to leaving the cue list 360px), arrow keys on the focused
    edge, double-click to reset; » collapses it to a strip that is one
    big button to bring it back. Width and collapsed are remembered
    (localStorage). Choosing settings or the rig opens a collapsed pane;
    selecting a cue doesn't.
  - Layout: the tab row holds show-wide things (lists, media folder, show
    settings); below it the Add row, then a row for the selected cue (move
    up/down, into/out of a group, delete), each disabled when it would do
    nothing (`availableMoves`).
  - A start, stop, pause or fade cue added with a cue selected targets it
    (`defaultTarget`); a fade only targets audio, video, image or group
    cues, so with anything else selected it starts without a target.
  - Right-clicking a cue selects it and opens a menu (`ContextMenu.tsx`):
    Group (puts the cue in a new group in its place, numbered like a new
    cue), Ungroup (groups only: replaces the group with its cues), into /
    out of group, move up / down, delete.
  - Drag and drop in the cue list: dropping on the top or bottom quarter of
    a row puts the cue before or after it; the middle of a group row puts
    it inside (at the end); below the list moves it to the end of the
    list. A group can't be dropped into itself or its own contents.
    Cue numbers are left as they are when cues move.
  - `schema.ts`: inspector fields from the JSON Schema: text, number,
    "flex" (number or unit string like `5s`, `-inf`), checkbox, enum
    dropdown, a cue picker for `target`, and YAML text for structured
    values (outputs, triggers, audio and video setup).
  - A media cue's `source` (`SourceInput.tsx`): a URL box with **From
    Drive…**, which opens Google's picker filtered to the cue's kind
    (audio/video/image MIME types; the picker takes no wildcards) with an
    "All files" tab, and stores `{google_drive_file: id, name}`. A Drive
    source shows by name with Change… / Remove; folder sources stay YAML.
    Picking a file is also what grants the app (`drive.file`) access to it.
  - `drive.ts`: Google Identity Services token client (token kept in page
    memory only), Google Picker for opening files, media and a save
    folder, Drive REST for read, update and multipart create.
  - Cue list tabs (click the active tab for list settings), a show settings
    panel, a problems panel that jumps to the cue, and an export dialog.
- Not yet: undo, richer editors for outputs/triggers, a "show package"
  download.

## QLab 5: what scripting allows

From QLab 5's AppleScript and OSC docs (December 2026):

- AppleScript documents the cue properties we need: `q number`, `q name`,
  `notes`, `continue mode`, `cue target`, `file target`, `start time`,
  `end time`, `play count`, `infinite loop`, `rate`, `preserve pitch`,
  `audio output patch name|number|id`, and
  `setLevel cue row r column c db x`. In the matrix, row 0 holds the main and
  output levels, column 0 holds the main and input levels, and rows 1.. ×
  columns 1.. are the crosspoints from file channels to cue outputs.
- The per-cue OSC property addresses weren't confirmed from the docs, so the
  exporter starts with AppleScript; OSC comes after.
- **Patches can't be configured by script.** A cue can choose a patch, but
  the patch's device, cue output names and routing can't be set. The
  exporter will print setup instructions for each patch instead.
- Not found yet; check on a Mac: the fade cue's duration and curve
  properties, and whether the integrated fade's in/out times can be set.

## The QLab exporter

`cute export qlab show.yaml -o show.applescript`, code in
`src/cute/export/qlab/`.

- **Plan, then render.** `plan.py` turns a show into steps (make cue, set
  property, set level, move) with neutral property names. `applescript.py`
  renders the steps. An OSC sender can render the same plan later.
- **Order:** make every cue list and cue, then set targets (so a cue can
  target a later one), then move each cue to the end of its list or group.
  Unnumbered cues get their number cleared, since QLab numbers new cues
  automatically.
- **Patches:** each audio device becomes a QLab patch, named by
  `x-qlab: {patch: ...}` on the device, else by the device id. Its cue
  outputs are the output channels the device routes, in show order. With
  no devices, cues stay on the default patch, laid out the same way. The
  script header and the CLI print what to set up by hand.
- **One patch per cue:** a cue sending to outputs on two devices plays
  through the patch covering the most of them; the rest are warned about.
- **Levels:** an audio cue with `outputs` sets every cue output column:
  unsent outputs to silence, and every crosspoint for sent ones (which
  needs the file's channel count). Fades set only the levels they give.
  -inf is written as -120 dB.
- **Media:** paths in the script start from one folder on the Mac,
  given when exporting or chosen when the script runs. By default that's
  the show folder (`--media-root PATH`), and paths are as the show gives
  them. With `--media-folder [PATH]` it's the media folder itself, and
  paths are taken relative to the show's `media_dir`
  (`media/sfx/rain.wav` → `sfx/rain.wav`). A file outside `media_dir` is
  warned about and kept at its relative place (`../fx/boom.wav`). A missing file is
  collected and reported in a dialog at the end rather than stopping the
  script.
- `examples/qlab-test/` is a test show with a checklist for a real QLab.

## Lighting

- **The rig** (`rig:` in the show; `cute/model/lighting.py`):
  - `fixture_types`: channels in DMX order, named by attribute (intensity,
    red, green, blue, white, amber, uv, cyan, magenta, yellow, pan, tilt,
    zoom, ...); `<attr>_fine` is a 16-bit low byte. Built in: dimmer, rgb,
    rgbw, rgba, drgb, drgbw. Later: types from Open Fixture Library or GDTF.
  - `fixtures`: id, name, type, `address` ("universe/address"; a plain
    number is universe 1; unpatched if omitted), optional console `channel`.
  - `groups`: id, name, fixture ids.
  - Checked when loaded: unknown types, unknown group members, ids shared
    between fixtures and groups, built-in type ids reused, overlapping
    patch, fixtures running past 512, console channels used twice.
  - The patch lives on the fixture, so a new venue edits addresses only.
- **Light cues** (`type: light`): `levels` maps a fixture or group id to an
  intensity (`80`) or attributes (`{intensity: 80, color: "#ff8800", pan:
  30}`); `dmx` sets raw values (0-255) by address; `duration` (default 3s)
  with optional split `up` / `down`. Delay is `pre_wait`, follow is
  `continue` + `post_wait`, as for any cue.
  - Levels are 0-100, pan and tilt included (percent of range). `color`
    sets red/green/blue, or cyan/magenta/yellow on CMY fixtures.
  - Group levels apply before fixture levels, so a fixture's own entry wins.
  - Show checks: an error for levels on unknown fixtures or groups; a
    warning for attributes none of the target's fixtures has.
- **Tracking** (`cute/lighting.py`): a cue changes only what it names.
  `tracked_looks(rig, cues)` gives each light cue's full state (levels and
  raw DMX), for exporters to cue-only systems like QLC+. `dmx_values`
  turns a state into DMX: unset attributes sit at home (pan/tilt 50,
  red/green/blue 100 so intensity alone gives white, everything else 0;
  intensity 0 until set); fixtures with color but no intensity channel get
  a virtual intensity that scales their color; 0-100 rounds half up (50%
  is 128).
- Not yet: blocking/assert/release, effects, console triggers
  (`{system: eos, cue: "47"}`), palettes/presets, fades with curves.
- QLab: a light cue exports as a memo cue (number, name, waits kept) with a
  warning; QLab's light patch can't be set up by script.
- Web app: a Rig panel (fixtures table with patch, groups as chips, custom
  types as channel lists); new fixtures copy the last one's type and go
  after it in the patch. A light cue's levels are rows of fixture or group,
  intensity slider, color, and "+ attribute" for what the fixtures have.
  `web/src/lighting.ts` mirrors the built-in types; keep them in step.

## QLC+ export

`cute export qlc show.yaml [-o out.qxw|out.zip]`, code in
`cute/export/qlc.py`; the web app's Export dialog offers it as a zip.
Checked by loading exports in QLC+ 4.14.3 (Ubuntu package, run offscreen
with `-w -p`) and reading DMX back through its web API after GOs: values
and tracking matched.

- **Fixtures**: a type that is just `intensity` is QLC+'s built-in Generic
  dimmer. Every other type gets a definition, manufacturer `cute`, model
  the type id, file `cute-<type>.qxf`. QLC+ falls back to
  `<workspace folder>/<Manufacturer>-<Model>.qxf` (spaces as `-`) for a
  definition it doesn't have, so they must sit beside the workspace.
  Attributes map to QLC+ channel presets (intensity → IntensityMasterDimmer,
  red → IntensityRed, pan → PositionPan, `_fine` → the Fine preset, ...);
  others get a group by name prefix and one 0-255 capability. Addresses and
  universes are 0-based in the file.
- **Scenes**: one per light cue, holding the full tracked look of every
  patched fixture (so a cue looks the same however it's reached). Raw
  `dmx` on unpatched addresses gets a one-channel Generic dimmer each.
- **Chaser** per cue list (tracking runs within a list), SpeedModes
  PerStep, played by a **Cue List** widget in the Virtual Console. A step's
  fade in is the cue's up time; its fade out is the *next* cue's down time,
  since QLC+ fades the outgoing step out as the next one fades in. GO →
  Hold 4294967294 (QLC+'s infinite); auto-follow and auto-continue become
  the hold. Steps write both `Hold` (current QLC+) and `Duration` (older).
- **Audio, video, image** cues → Audio and Video functions with a toggle
  button each. Not chaser steps: a chaser stops a step's function when it
  moves on, which would cut the sound. Volume is the level as linear gain.
  Media paths are relative to the workspace's folder.
- Left out, with notes: start/stop/pause/fade/script cues, triggers, pre waits,
  disarming, playback start/end/rate/routing, video layers and opacity.
  Memos, waits and groups are dropped silently.
- Later: timeline groups as Shows (tracks), fixture groups, hotkey
  triggers as button keys.

## Scripts

A `script` cue (RUNTIME.md §4.4) runs a short Luau program that drives the
show: start, stop, pause, GO, standby, read cue states, `math.random`. It's
for choices made at run time ("play one of these depending on ..."); a
plain random pick is already `start_random`.

- **Safety first.** A show file is passed around like a document, so a
  script can do nothing a start, stop or pause cue couldn't: no files,
  network, processes, clock or player internals, a fresh environment per
  run, and limits on work and memory. No trust prompt is needed because
  there is nothing to trust.
- **Why Luau.** It was made to run untrusted code (Roblox): a small
  allowlisted library, no `load` or `debug`, interrupts for runaway code,
  and a Rust embedding (mlua) for cute-player. Lua's syntax is the one
  show-control people meet elsewhere.
- **Reference engine.** Python has no Luau binding; lupa's Lua 5.1 runs the
  shared subset, so conformance cases keep to it (RUNTIME.md §10).
- **Exports.** QLab: a memo cue (number and waits kept) with a warning.
  QLC+: left out with a note.
- **Later, separately:** actions outside the player (a command, an HTTP
  call) mapped by name on each machine, like the device patch, so the show
  file only ever names an action and never holds one.
- Stages: format and spec (done), reference engine and conformance cases
  (done: `cute/script.py`, cases 20-22), web editor (done), cute-player
  (done).
- **Web editor:** the code field (`CodeInput`) is monospace, Tab indents
  (Esc first to Tab out), and **Insert cue id…** puts a quoted id in by
  its label, since web ids are UUIDs; the ids a script quotes are listed
  by label. `Show.warning_issues` checks the literal ids in `show` calls
  (`ScriptCue.show_calls`, which skips comments and other strings), so
  every front end gets the same warning. No compile check in the
  browser: Pyodide has no Lua, and Luau isn't Lua 5.1 anyway.
- In cute-player (done; mlua 0.12 with vendored Luau): a new `Lua` per run
  with only the libraries the allowlist draws on, the script's own
  environment table built from §4.4's list, a 16 MB memory limit, and
  `set_interrupt` counting work (200k interrupts, about 10 ms of a tight
  loop; 250 ms wall clock as a backstop). Luau's interrupt also fires in
  string matching, so a runaway pattern is stopped there too, which the
  Lua 5.1 reference engine can't do. The engine runs scripts itself
  (`ScriptHost` over `Engine`), and the conformance cases pass unchanged.

## Planned
- **QLab adapter** builds a list of operations (create cue, set property),
  then renders it as live OSC to a Mac on the network, or as an AppleScript
  file to run there. QLab's workspace file format is undocumented: avoid.

## Stages

0. Core model, basic cues (memo, wait, group, start, stop, pause), YAML/JSON,
   schema, validation, CLI. **Done.**
1. Audio: audio and fade cues, outputs and devices, QLab AppleScript
   exporter. **Done; waiting on testing with a real QLab.** Then a QLab OSC
   sender.
2. Lighting: rig, levels, tracking, web editing, QLC+ export. **Done.**
   Next: console triggers and Eos export.
3. Video: stages, displays, video and image cues, picture fades, QLab
   export. **Done; waiting on testing with a real QLab.**
3a. Web app skeleton: API, cue list, inspector, Drive and local files, QLab
   export. **Done; Google sign-in untested with a real Google project.**
3b. Script cues (Luau): format, spec, reference engine (Lua 5.1 sandbox)
   and conformance cases, web editor, cute-player. **Done.**
4. More targets. Candidates: ETC Eos (ASCII/CSV import, OSC; testable on
   Windows with Eos Nomad), USITT ASCII, grandMA3, Show Cue Systems
   (XML, Windows), Linux Show Player (JSON), and paperwork (CSV, PDF/HTML
   cue sheets).

Round trips (importing from a tool back into the model) are out of scope for
now. Stable ids and `x-` extensions keep that possible later; exporters
should record the tool's own ids under their extension key where they can.
