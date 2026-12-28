# Changelog

What changed in each release of cute: the Python library, its command line
and the web editor. Versions follow [semantic versioning](https://semver.org):
while it is 0.x, cute is in alpha, and any release may change how things work.

Add a line under **Unreleased** with each change worth telling a user about;
a release turns that section into its version's notes (see RELEASING.md).

## [Unreleased]

## [0.1.0] - 2026-12-28

The first alpha. Show file format version 1 (`cute: 1`).

### The show format
- Cue lists in YAML, JSON or Python, with a JSON Schema.
- Cues: audio, video, image, fade, start, stop, pause, wait, group, memo,
  light and script (Luau).
- Audio outputs, devices, levels in dB, sends with channel matrices.
- Video stages and displays, picture geometry and picture fades.
- Triggers: hotkey, MIDI, timecode, wall clock, OSC, another cue's start
  or end; continue modes and retriggering.
- Lighting: a rig (fixture types, fixtures, patch, groups) and light cues
  with tracking.
- Media from local files, URLs or Google Drive, checked by SHA-256;
  `cute media fetch` gets them.
- A runtime spec (RUNTIME.md) for what running a show means, a reference
  engine, and conformance cases for players.

### Exports
- QLab 5 (AppleScript that builds the workspace).
- QLC+ (workspace, fixture definitions, scenes and chasers).

### The web editor
- Edit shows in the browser (the library runs there with Pyodide): a cue
  list with drag-and-drop and groups, an inspector, cue colors, a rig and
  levels editor, problems linked to their cues.
- Open and save local files or Google Drive files; link a local media
  folder; export to QLab and QLC+.

[Unreleased]: https://github.com/will-snavely/cute/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/will-snavely/cute/releases/tag/v0.1.0
