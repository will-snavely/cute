# cutey

Describe a live show's cue list once, in YAML, JSON or Python, then convert it
for show-control tools such as QLab.

Status: stage 0. The core model and file format work; no cue types for audio,
video or lighting yet, and no exporters. See [DESIGN.md](DESIGN.md).

## Setup

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

## Command line

```sh
cutey validate examples/basic.yaml        # check one or more show files
cutey convert show.yaml show.json         # rewrite as JSON (or YAML)
cutey schema -o schema/cutey.schema.json  # JSON Schema for editors
```

With the schema written to `schema/cutey.schema.json`, the YAML extension for
VS Code gives completion and checking in any show file that starts with:

```yaml
# yaml-language-server: $schema=../schema/cutey.schema.json
```

## Python

```python
from cutey import Show, CueList, GroupCue, MemoCue, StopCue, dumps

show = Show(
    title="Our show",
    cue_lists=[
        CueList(id="main", cues=[
            GroupCue(id="preshow", number="1", cues=[MemoCue(name="music goes here")]),
            StopCue(number="2", target="preshow", continue_mode="auto_continue"),
        ]),
    ],
)
print(dumps(show))
```
