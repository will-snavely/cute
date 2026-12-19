# cutey

Describe a live show's cue list once, in YAML, JSON or Python, then convert it
for show-control tools such as QLab.

Status: basic cues, triggers, audio, video and images work, with an
exporter to QLab 5. Lighting is still to come. See [DESIGN.md](DESIGN.md).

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
cutey media fetch show.yaml               # download media from cues' source URLs
cutey export qlab show.yaml -o show.applescript   # script that builds the cues in QLab 5
```

Run the exported script on the Mac in Script Editor, with an empty QLab 5
workspace in front. It asks for the show folder so it can find the media
(or pass `--media-root /path/on/the/mac`). If the media lives somewhere
else, point at the media folder itself with `--media-folder /Volumes/SFX`,
or `--media-folder` alone to have the script ask for it. The patches it needs and anything
it couldn't do are listed at the top of the script.
[examples/qlab-test/](examples/qlab-test/) is a test show with a checklist.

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
