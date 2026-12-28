# cute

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
cute validate examples/basic.yaml        # check one or more show files
cute convert show.yaml show.json         # rewrite as JSON (or YAML)
cute schema -o schema/cute.schema.json  # JSON Schema for editors
cute media fetch show.yaml               # download media from cues' sources (URLs, Google Drive)
cute drive login                         # sign in to Google Drive (see below)
cute export qlab show.yaml -o show.applescript   # script that builds the cues in QLab 5
cute export qlc show.yaml                        # QLC+ 4 workspace (show.qxw) beside the show
```

The QLC+ export writes `show.qxw` and a fixture definition (`cute-<type>.qxf`)
for each fixture type the rig uses; QLC+ finds them beside the workspace,
so keep them together. Open it and run the show from the Virtual Console's
cue list (patch the universes to your DMX output first). `-o other/place.qxw`
writes elsewhere, with media paths adjusted; `-o show.zip` zips it all.

Run the exported script on the Mac in Script Editor, with an empty QLab 5
workspace in front. It asks for the show folder so it can find the media
(or pass `--media-root /path/on/the/mac`). If the media lives somewhere
else, point at the media folder itself with `--media-folder /Volumes/SFX`,
or `--media-folder` alone to have the script ask for it. The patches it needs and anything
it couldn't do are listed at the top of the script.
[examples/qlab-test/](examples/qlab-test/) is a test show with a checklist.

With the schema written to `schema/cute.schema.json`, the YAML extension for
VS Code gives completion and checking in any show file that starts with:

```yaml
# yaml-language-server: $schema=../schema/cute.schema.json
```

## Media in Google Drive

Cues can take their media from Google Drive, by file id or by name inside
a Drive folder (see [examples/drive.yaml](examples/drive.yaml)).
`cute media fetch` downloads the files onto the show computer. It needs
a one-time setup:

1. Install the Drive extra: `pip install -e '.[drive]'`.
2. In the [Google Cloud console](https://console.cloud.google.com/), make
   a project, enable the **Google Drive API**, and set up the OAuth consent
   screen (External, in Testing, with your own Google account added as a
   test user).
3. Create an **OAuth client ID** of type **Desktop app** and download its
   JSON to `~/.config/cute/google-client.json`.
4. `cute drive login` opens the browser to sign in. Access is read-only.

While the consent screen is in Testing, Google expires the sign-in after
7 days; run `cute drive login` again when `fetch` asks you to.

## Web app

A browser editor for shows: cue lists, an inspector, problem checking and
QLab export. Shows open from and save to your Google Drive or local files.

**Hosted:** https://will-snavely.github.io/cute/. It's fully static: the
cute Python library runs in your browser with
[Pyodide](https://pyodide.org), so nothing is sent to a server. The first
visit downloads about 10 MB of Python runtime; later visits use the cache.
The `Test and deploy` workflow rebuilds it on every push to `main`. To
build the same thing locally:

```sh
pip wheel --no-deps -w web/public/py .   # the library, for the browser
cd web && npm run build:pages            # into web/dist; serve it with any static server
```

To pick cue files from your own media folder, click **Link media folder…**
above the cue list, then **Browse…** on a cue's file field. Paths are
saved relative to the show file, under the show's media folder
(`media_dir`). The browser only reads file names; nothing is uploaded.

A **script** cue holds a short Luau program that drives the show when it
runs ([RUNTIME.md](RUNTIME.md) §4.4); players run it, not the web app.
Use **Insert cue id…** under the code to put a cue's id in by name; the
cues a script names are listed by label below it, and an id that isn't
in the show is a warning.

**Local, with a Python server:**

```sh
pip install -e '.[web]'
cd web && npm install && npm run build && cd ..   # builds into src/cute/web/static
cute serve                                       # http://127.0.0.1:8000
```

For development, run `cute serve --reload` and, in `web/`, `npm run dev`
(http://localhost:5173, which proxies `/api` to port 8000). Tests:
`npm test` in `web/`; `pytest` covers the API.

Google Drive in the browser is optional. To turn it on, in the same Google
Cloud project as above:

1. Enable the **Google Picker API** too.
2. Create an **OAuth client ID** of type **Web application**. Under
   *Authorized JavaScript origins* add where the app runs:
   `https://will-snavely.github.io` for the hosted app, and
   `http://localhost:8000` and `http://localhost:5173` for local use.
3. Create an **API key**, restricted to the Picker API and those origins.
4. Give the app the three values:
   - Hosted: in the GitHub repo's *Settings > Secrets and variables >
     Actions > Variables*, set `GOOGLE_CLIENT_ID`, `GOOGLE_API_KEY` and
     `GOOGLE_APP_ID` (the project number), then rerun the workflow. They
     aren't secret: any browser app's client id and key are visible in the page.
   - `cute serve`:
     ```sh
     export CUTE_GOOGLE_CLIENT_ID=....apps.googleusercontent.com
     export CUTE_GOOGLE_API_KEY=...
     export CUTE_GOOGLE_APP_ID=...   # the project number
     ```
   - The OAuth consent screen must list `drive.file`. While it's in
     Testing, only the test users you add can sign in; publishing it needs
     no Google review for `drive.file`.

The app asks only for `drive.file`: it can see the show files you pick or
save with it, nothing else. Your Google token stays in the browser; the
server never sees it, your shows or your media.

The hosted app's [privacy policy](https://will-snavely.github.io/cute/privacy.html)
and [terms of service](https://will-snavely.github.io/cute/terms.html) live in
`web/public/`, and are linked from its Help menu. Use those URLs on the
Google OAuth consent screen.

## Python

```python
from cute import Show, CueList, GroupCue, MemoCue, StopCue, dumps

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

## Releases

cute is in alpha (0.x): expect changes. [CHANGELOG.md](CHANGELOG.md) says
what changed in each release; [RELEASING.md](RELEASING.md) covers working
on it and cutting a release.

## License

MIT. See [LICENSE](LICENSE).

The seal logo (`web/public/logo-*.png`) is the seal emoji from Google's
[Noto Emoji](https://github.com/googlefonts/noto-emoji), resized, used under the
[Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
