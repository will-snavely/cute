import hashlib
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest
from pydantic import ValidationError

import cutey
from cutey import AudioCue, CueList, Show
from cutey.cli import main
from cutey.export.qlab import build_plan
from cutey.export.qlab.plan import MediaFile, SetProperty
from cutey.fetch import FetchStatus, fetch_media
from cutey.media import file_name_from_url

CONTENT = b"RIFF fake audio bytes"
SHA = hashlib.sha256(CONTENT).hexdigest()


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def server(tmp_path):
    """A local HTTP server serving tmp_path/served; yields its base URL."""
    root = tmp_path / "served"
    (root / "sfx").mkdir(parents=True)
    (root / "sfx" / "thunder.wav").write_bytes(CONTENT)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(_QuietHandler, directory=str(root)))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def show_of(*cues, **kw):
    return Show(cue_lists=[CueList(cues=list(cues))], **kw)


# --- the model ---------------------------------------------------------------


def test_file_or_source_required():
    with pytest.raises(ValidationError, match="give a file, a source URL, or both"):
        AudioCue()


def test_source_only_uses_media_dir():
    cue = AudioCue(source="https://example.com/sfx/thunder.wav")
    assert show_of(cue).media_path(cue) == "media/thunder.wav"
    assert show_of(cue, media_dir="sound/downloads").media_path(cue) == "sound/downloads/thunder.wav"


def test_explicit_file_wins():
    cue = AudioCue(file="fx/boom.wav", source="https://example.com/sfx/thunder.wav")
    assert show_of(cue).media_path(cue) == "fx/boom.wav"


def test_path_not_written_back():
    show = show_of(AudioCue(id="a", source="https://example.com/a.wav"))
    assert "file" not in cutey.io.to_data(show)["cue_lists"][0]["cues"][0]


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("https://example.com/sfx/thunder.wav", "thunder.wav"),
        ("https://example.com/sfx/rain%20loop.wav?dl=1#x", "rain loop.wav"),
        ("https://example.com/a/b:c*d.wav", "b_c_d.wav"),
    ],
)
def test_file_name_from_url(url, name):
    assert file_name_from_url(url) == name


def test_file_name_from_url_without_a_name():
    assert file_name_from_url("https://example.com/").startswith("download-")


@pytest.mark.parametrize("bad", ["ftp://example.com/a.wav", "example.com/a.wav", "https:///a.wav"])
def test_bad_sources(bad):
    with pytest.raises(ValidationError, match="not an http or https URL"):
        AudioCue(source=bad)


def test_sha256_checked_and_lowercased():
    assert AudioCue(file="a.wav", sha256=SHA.upper()).sha256 == SHA
    with pytest.raises(ValidationError):
        AudioCue(file="a.wav", sha256="abc")


def test_colliding_sources_rejected():
    with pytest.raises(ValidationError, match="from different sources"):
        show_of(AudioCue(number="1", source="https://a.example/x/thunder.wav"),
                AudioCue(number="2", source="https://b.example/y/thunder.wav"))


def test_source_colliding_with_local_file_rejected():
    with pytest.raises(ValidationError, match="from different sources"):
        show_of(AudioCue(number="1", file="media/thunder.wav"),
                AudioCue(number="2", source="https://a.example/thunder.wav"))


def test_same_source_twice_is_fine():
    url = "https://a.example/thunder.wav"
    show = show_of(AudioCue(number="1", source=url), AudioCue(number="2", source=url))
    assert show.problems() == []


def test_qlab_export_uses_resolved_path():
    show = show_of(AudioCue(source="https://example.com/sfx/thunder.wav"))
    files = [s.value for s in build_plan(show).steps if isinstance(s, SetProperty) and s.prop == "file"]
    assert files == [MediaFile("media/thunder.wav")]


# --- fetching ----------------------------------------------------------------


def test_fetch_downloads_then_finds_it_present(server, tmp_path):
    show = show_of(AudioCue(source=f"{server}/sfx/thunder.wav"))
    [r] = fetch_media(show, tmp_path)
    assert (r.status, r.path, r.sha256) == (FetchStatus.DOWNLOADED, "media/thunder.wav", SHA)
    assert (tmp_path / "media" / "thunder.wav").read_bytes() == CONTENT
    [r] = fetch_media(show, tmp_path)
    assert r.status is FetchStatus.PRESENT


def test_fetch_verifies_existing_file(server, tmp_path):
    show = show_of(AudioCue(source=f"{server}/sfx/thunder.wav", sha256=SHA))
    fetch_media(show, tmp_path)
    [r] = fetch_media(show, tmp_path)
    assert r.status is FetchStatus.VERIFIED


def test_fetch_leaves_mismatched_file_alone(server, tmp_path):
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "thunder.wav").write_bytes(b"edited locally")
    show = show_of(AudioCue(source=f"{server}/sfx/thunder.wav", sha256=SHA))
    [r] = fetch_media(show, tmp_path)
    assert r.status is FetchStatus.MISMATCH and not r.ok
    assert (tmp_path / "media" / "thunder.wav").read_bytes() == b"edited locally"
    [r] = fetch_media(show, tmp_path, force=True)
    assert r.status is FetchStatus.DOWNLOADED
    assert (tmp_path / "media" / "thunder.wav").read_bytes() == CONTENT


def test_fetch_rejects_download_with_wrong_sha(server, tmp_path):
    show = show_of(AudioCue(source=f"{server}/sfx/thunder.wav", sha256="0" * 64))
    [r] = fetch_media(show, tmp_path)
    assert r.status is FetchStatus.FAILED and "doesn't match" in r.message
    assert not any((tmp_path / "media").iterdir())


def test_fetch_reports_http_errors(server, tmp_path):
    show = show_of(AudioCue(source=f"{server}/missing.wav"))
    [r] = fetch_media(show, tmp_path)
    assert r.status is FetchStatus.FAILED and "HTTP 404" in r.message
    assert not (tmp_path / "media" / "missing.wav.part").exists()


def test_fetch_each_file_once_and_skips_local_cues(server, tmp_path):
    url = f"{server}/sfx/thunder.wav"
    show = show_of(AudioCue(number="1", source=url), AudioCue(number="2", source=url),
                   AudioCue(number="3", file="local.wav"))
    assert len(fetch_media(show, tmp_path)) == 1


# --- CLI ---------------------------------------------------------------------


def test_cli_fetch_and_validate(server, tmp_path, capsys):
    path = tmp_path / "show.yaml"
    path.write_text(f"cue_lists:\n- cues:\n  - {{type: audio, number: '1', source: '{server}/sfx/thunder.wav'}}\n")

    assert main(["validate", str(path)]) == 0
    assert "media/thunder.wav not downloaded yet" in capsys.readouterr().out

    assert main(["media", "fetch", str(path)]) == 0
    out = capsys.readouterr().out
    assert "downloaded media/thunder.wav" in out and SHA in out

    assert main(["validate", str(path)]) == 0
    assert "warning" not in capsys.readouterr().out


def test_cli_fetch_failure_exit_code(server, tmp_path, capsys):
    path = tmp_path / "show.yaml"
    path.write_text(f"cue_lists:\n- cues:\n  - {{type: audio, source: '{server}/nope.wav'}}\n")
    assert main(["media", "fetch", str(path)]) == 1
    assert "failed" in capsys.readouterr().err
