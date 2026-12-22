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
cutey media fetch show.yaml               # download media from cues' sources (URLs, Google Drive)
cutey drive login                         # sign in to Google Drive (see below)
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

## Media in Google Drive

Cues can take their media from Google Drive, by file id or by name inside
a Drive folder (see [examples/drive.yaml](examples/drive.yaml)).
`cutey media fetch` downloads the files onto the show computer. It needs
a one-time setup:

1. Install the Drive extra: `pip install -e '.[drive]'`.
2. In the [Google Cloud console](https://console.cloud.google.com/), make
   a project, enable the **Google Drive API**, and set up the OAuth consent
   screen (External, in Testing, with your own Google account added as a
   test user).
3. Create an **OAuth client ID** of type **Desktop app** and download its
   JSON to `~/.config/cutey/google-client.json`.
4. `cutey drive login` opens the browser to sign in. Access is read-only.

While the consent screen is in Testing, Google expires the sign-in after
7 days; run `cutey drive login` again when `fetch` asks you to.

## Web app

A browser editor for shows: cue lists, an inspector, problem checking and
QLab export. Shows open from and save to your Google Drive or local files.

```sh
pip install -e '.[web]'
cd web && npm install && npm run build && cd ..   # builds into src/cutey/web/static
cutey serve                                       # http://127.0.0.1:8000
```

For development, run `cutey serve --reload` and, in `web/`, `npm run dev`
(http://localhost:5173, which proxies `/api` to port 8000). Tests:
`npm test` in `web/`; `pytest` covers the API.

Google Drive in the browser is optional. To turn it on, in the same Google
Cloud project as above:

1. Enable the **Google Picker API** too.
2. Create an **OAuth client ID** of type **Web application**. Under
   *Authorized JavaScript origins* add where the app runs, such as
   `http://localhost:8000` and `http://localhost:5173`, and later the
   hosted address.
3. Create an **API key**, restricted to the Picker API and your origins.
4. Set the environment for `cutey serve`:
   ```sh
   export CUTEY_GOOGLE_CLIENT_ID=....apps.googleusercontent.com
   export CUTEY_GOOGLE_API_KEY=...
   export CUTEY_GOOGLE_APP_ID=...   # the project number
   ```

The app asks only for `drive.file`: it can see the show files you pick or
save with it, nothing else. Your Google token stays in the browser; the
server never sees it, your shows or your media.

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
