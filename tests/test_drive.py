import hashlib
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from pydantic import ValidationError

import cutey
from cutey import AudioCue, CueList, Show
from cutey.cli import main
from cutey.drive import DriveClient, DriveError, NotSignedIn
from cutey.fetch import FetchStatus, fetch_media
from cutey.model.media import FolderFile, GoogleDriveFile, describe_source

TOKEN = "test-token"
FOLDER = "folder000001"
THUNDER = b"thunder bytes"
RAIN = b"rain bytes"


def _sums(content):
    return hashlib.sha256(content).hexdigest(), hashlib.md5(content).hexdigest()


class FakeDrive:
    """Just enough of the Drive v3 API: files.get (metadata and alt=media) and files.list."""

    def __init__(self):
        self.files = {
            FOLDER: {"name": "Show media", "mimeType": "application/vnd.google-apps.folder", "parents": []},
            "file00000001": {"name": "thunder.wav", "mimeType": "audio/wav", "parents": [FOLDER], "content": THUNDER},
            "subfolder001": {"name": "sfx", "mimeType": "application/vnd.google-apps.folder", "parents": [FOLDER]},
            "file00000002": {"name": "rain.wav", "mimeType": "audio/wav", "parents": ["subfolder001"], "content": RAIN},
            "dup000000001": {"name": "dup.wav", "mimeType": "audio/wav", "parents": [FOLDER], "content": b"a"},
            "dup000000002": {"name": "dup.wav", "mimeType": "audio/wav", "parents": [FOLDER], "content": b"b"},
            "doc000000001": {"name": "notes", "mimeType": "application/vnd.google-apps.document", "parents": [FOLDER]},
            "quote0000001": {"name": "it's.wav", "mimeType": "audio/wav", "parents": [FOLDER], "content": b"q"},
        }

    def meta(self, file_id):
        f = self.files[file_id]
        data = {"id": file_id, "name": f["name"], "mimeType": f["mimeType"]}
        if "content" in f:
            data["sha256Checksum"], data["md5Checksum"] = _sums(f["content"])
        return data


_Q = re.compile(r"^'((?:[^'\\]|\\.)*)' in parents and name = '((?:[^'\\]|\\.)*)' and trashed = false$")


def _unescape(s):
    return re.sub(r"\\(.)", r"\1", s)


@pytest.fixture
def drive():
    fake = FakeDrive()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, code, body, kind="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                return self.send(401, b"{}")
            url = urlsplit(self.path)
            params = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path == "/drive/v3/files":
                m = _Q.match(params["q"])
                parent, name = _unescape(m[1]), _unescape(m[2])
                found = [fake.meta(i) for i, f in fake.files.items() if parent in f["parents"] and f["name"] == name]
                return self.send(200, json.dumps({"files": found}).encode())
            file_id = unquote(url.path.removeprefix("/drive/v3/files/"))
            if file_id not in fake.files:
                return self.send(404, b"{}")
            if params.get("alt") == "media":
                return self.send(200, fake.files[file_id]["content"], "application/octet-stream")
            return self.send(200, json.dumps(fake.meta(file_id)).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = DriveClient(lambda: TOKEN, api=f"http://127.0.0.1:{server.server_port}/drive/v3")
    yield fake, client
    server.shutdown()


def show_of(*cues):
    return Show(media_folders={"show": {"google_drive_folder": FOLDER}}, cue_lists=[CueList(cues=list(cues))])


# --- the format --------------------------------------------------------------


def test_drive_sources_parse_and_round_trip():
    text = f"""
media_folders:
  show: {{google_drive_folder: {FOLDER}}}
cue_lists:
- cues:
  - {{type: audio, number: '1', source: {{google_drive_file: file00000001, name: thunder.wav}}}}
  - {{type: audio, number: '2', source: {{folder: show, name: sfx/rain.wav}}}}
  - {{type: audio, number: '3', source: 'https://example.com/wind.wav'}}
"""
    show = cutey.loads(text)
    sources = [c.source for c in show.walk()]
    assert isinstance(sources[0], GoogleDriveFile) and isinstance(sources[1], FolderFile)
    assert [show.media_path(c) for c in show.walk()] == ["media/thunder.wav", "media/sfx/rain.wav", "media/wind.wav"]
    assert cutey.loads(cutey.dumps(show)) == show


def test_drive_file_needs_a_name():
    with pytest.raises(ValidationError, match="needs a name"):
        AudioCue(source={"google_drive_file": "file00000001"})
    assert AudioCue(file="x.wav", source={"google_drive_file": "file00000001"}).file == "x.wav"


def test_unknown_media_folder_rejected():
    with pytest.raises(ValidationError, match="unknown media folder 'nope'"):
        show_of(AudioCue(number="1", source={"folder": "nope", "name": "a.wav"}))


@pytest.mark.parametrize("bad", ["/abs.wav", "../up.wav", "a/../../b.wav", "."])
def test_folder_names_must_stay_inside(bad):
    with pytest.raises(ValidationError):
        FolderFile(folder="show", name=bad)


def test_describe_source():
    assert describe_source(GoogleDriveFile(google_drive_file="file00000001", name="a")) == "Google Drive file file00000001"
    assert describe_source(FolderFile(folder="show", name="a.wav")) == "'a.wav' in media folder 'show'"


# --- the client --------------------------------------------------------------


def test_client_file_and_find(drive):
    _, client = drive
    assert client.file("file00000001").name == "thunder.wav"
    assert client.find(FOLDER, "sfx/rain.wav").id == "file00000002"
    assert client.find(FOLDER, "it's.wav").id == "quote0000001"  # quotes are escaped in the query


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda c: c.find(FOLDER, "missing.wav"), "no file named 'missing.wav'"),
        (lambda c: c.find(FOLDER, "nope/rain.wav"), "no folder named 'nope'"),
        (lambda c: c.find(FOLDER, "dup.wav"), "2 items are named 'dup.wav'"),
        (lambda c: c.find(FOLDER, "sfx"), "is a folder, not a file"),
        (lambda c: c.file("doc000000001"), "Google Docs-type file"),
        (lambda c: c.file("missing00001"), "wasn't found, or isn't shared"),
    ],
)
def test_client_errors(drive, call, message):
    _, client = drive
    with pytest.raises(DriveError, match=message):
        call(client)


def test_client_expired_token(drive):
    _, client = drive
    bad = DriveClient(lambda: "wrong", api=client._api)
    with pytest.raises(DriveError, match="cutey drive login"):
        bad.file("file00000001")


# --- fetching ----------------------------------------------------------------


def test_fetch_by_id_and_by_folder(drive, tmp_path):
    _, client = drive
    show = show_of(
        AudioCue(number="1", source={"google_drive_file": "file00000001", "name": "thunder.wav"}),
        AudioCue(number="2", source={"folder": "show", "name": "sfx/rain.wav"}),
    )
    results = fetch_media(show, tmp_path, drive=lambda: client)
    assert [r.status for r in results] == [FetchStatus.DOWNLOADED] * 2
    assert (tmp_path / "media" / "thunder.wav").read_bytes() == THUNDER
    assert (tmp_path / "media" / "sfx" / "rain.wav").read_bytes() == RAIN
    # Second time: checked against Drive's checksum.
    assert [r.status for r in fetch_media(show, tmp_path, drive=lambda: client)] == [FetchStatus.VERIFIED] * 2


def test_fetch_notices_drive_copy_changed(drive, tmp_path):
    fake, client = drive
    show = show_of(AudioCue(number="1", source={"folder": "show", "name": "thunder.wav"}))
    fetch_media(show, tmp_path, drive=lambda: client)
    fake.files["file00000001"]["content"] = b"new thunder"
    [r] = fetch_media(show, tmp_path, drive=lambda: client)
    assert r.status is FetchStatus.MISMATCH and "changed there or here" in r.message
    [r] = fetch_media(show, tmp_path, force=True, drive=lambda: client)
    assert r.status is FetchStatus.DOWNLOADED
    assert (tmp_path / "media" / "thunder.wav").read_bytes() == b"new thunder"


def test_fetch_refuses_when_pinned_sha_differs_from_drive(drive, tmp_path):
    _, client = drive
    show = show_of(AudioCue(number="1", sha256="0" * 64, source={"folder": "show", "name": "thunder.wav"}))
    [r] = fetch_media(show, tmp_path, drive=lambda: client)
    assert r.status is FetchStatus.FAILED and "changed since its sha256 was pinned" in r.message
    assert not (tmp_path / "media" / "thunder.wav").exists()


def test_fetch_reports_drive_errors_per_file(drive, tmp_path):
    _, client = drive
    show = show_of(
        AudioCue(number="1", source={"folder": "show", "name": "dup.wav"}),
        AudioCue(number="2", source={"folder": "show", "name": "thunder.wav"}),
    )
    results = fetch_media(show, tmp_path, drive=lambda: client)
    assert [r.status for r in results] == [FetchStatus.FAILED, FetchStatus.DOWNLOADED]


def test_fetch_without_sign_in(tmp_path):
    calls = []

    def not_signed_in():
        calls.append(1)
        raise NotSignedIn("not signed in to Google Drive; run: cutey drive login")

    show = show_of(
        AudioCue(number="1", source={"folder": "show", "name": "a.wav"}),
        AudioCue(number="2", source={"folder": "show", "name": "b.wav"}),
    )
    results = fetch_media(show, tmp_path, drive=not_signed_in)
    assert all(r.status is FetchStatus.FAILED and "cutey drive login" in r.message for r in results)
    assert len(calls) == 1  # signing in is tried once, not per file


# --- sign-in -----------------------------------------------------------------


def test_token_provider_without_token(tmp_path, monkeypatch):
    from cutey.google_auth import token_provider

    monkeypatch.setenv("CUTEY_CONFIG_DIR", str(tmp_path))
    with pytest.raises(DriveError, match="cutey drive login|isn't installed"):
        token_provider()


def test_login_without_client_file(tmp_path, monkeypatch):
    from cutey.google_auth import login

    monkeypatch.setenv("CUTEY_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("CUTEY_GOOGLE_CLIENT_SECRETS", raising=False)
    with pytest.raises(DriveError, match="no Google OAuth client file|isn't installed"):
        login()


def test_cli_logout(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CUTEY_CONFIG_DIR", str(tmp_path))
    assert main(["drive", "logout"]) == 0
    assert "wasn't signed in" in capsys.readouterr().out
    (tmp_path / "google-token.json").write_text("{}")
    assert main(["drive", "logout"]) == 0
    assert "signed out" in capsys.readouterr().out
    assert not (tmp_path / "google-token.json").exists()
