"""The web app's API."""

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from cute.web.app import create_app  # noqa: E402


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(static_dir=None))


def _show(*cues, **extra):
    return {"cute": 1, "title": "Test", "cue_lists": [{"id": "main", "cues": list(cues)}], **extra}


def test_config_without_google(client, monkeypatch):
    monkeypatch.delenv("CUTE_GOOGLE_CLIENT_ID", raising=False)
    assert client.get("/api/config").json() == {"google": None}


def test_config_with_google(client, monkeypatch):
    monkeypatch.setenv("CUTE_GOOGLE_CLIENT_ID", "abc.apps.googleusercontent.com")
    monkeypatch.setenv("CUTE_GOOGLE_API_KEY", "key")
    google = client.get("/api/config").json()["google"]
    assert google == {"client_id": "abc.apps.googleusercontent.com", "api_key": "key", "app_id": ""}


def test_schema(client):
    schema = client.get("/api/schema").json()
    assert "cue_lists" in schema["properties"]


def test_check_ok_normalizes(client):
    result = client.post("/api/check", json={"show": _show({"type": "memo", "name": "Hi"})}).json()
    assert result["ok"] and result["errors"] == []
    cue = result["show"]["cue_lists"][0]["cues"][0]
    assert cue["id"]  # filled in
    assert cue["name"] == "Hi"


def test_check_field_error_points_at_cue(client):
    show = _show({"type": "memo", "id": "m"}, {"type": "audio", "id": "snd", "file": "a.wav", "level": "loud"})
    result = client.post("/api/check", json={"show": show}).json()
    assert not result["ok"] and result["show"] is None
    [error] = result["errors"]
    assert error["path"] == ["cue_lists", 0, "cues", 1, "level"]
    assert error["cue_id"] == "snd"
    assert error["field"] == "level"


def test_check_error_in_group(client):
    show = _show({"type": "group", "id": "g", "cues": [{"type": "wait", "id": "w", "duration": "soon"}]})
    [error] = client.post("/api/check", json={"show": show}).json()["errors"]
    assert error["path"] == ["cue_lists", 0, "cues", 0, "cues", 0, "duration"]
    assert error["cue_id"] == "w" and error["field"] == "duration"


def test_check_missing_field(client):
    show = _show({"type": "audio", "id": "snd"})
    errors = client.post("/api/check", json={"show": show}).json()["errors"]
    assert errors and all(e["cue_id"] == "snd" for e in errors)


def test_check_show_wide_issue(client):
    show = _show({"type": "stop", "id": "s", "target": "ghost"})
    result = client.post("/api/check", json={"show": show}).json()
    assert not result["ok"]
    assert result["show"] is not None  # still readable, so the editor keeps working
    [error] = result["errors"]
    assert error["cue_id"] == "s" and error["field"] == "target"


def test_parse_yaml_keeps_numbers(client):
    text = "cute: 1\ncue_lists:\n  - cues:\n      - {type: memo, number: 1.10}\n"
    result = client.post("/api/parse", json={"text": text}).json()
    assert result["ok"]
    assert result["show"]["cue_lists"][0]["cues"][0]["number"] == "1.10"


def test_parse_invalid_show_returns_data(client):
    text = "cute: 1\ncue_lists:\n  - cues:\n      - {type: wait, id: w, duration: soon}\n"
    result = client.post("/api/parse", json={"text": text}).json()
    assert not result["ok"] and result["show"] is None
    assert result["data"]["cue_lists"][0]["cues"][0]["duration"] == "soon"


def test_parse_bad_text(client):
    result = client.post("/api/parse", json={"text": "cute: [", "format": "yaml"}).json()
    assert not result["ok"] and "can't read" in result["errors"][0]["message"]
    result = client.post("/api/parse", json={"text": "[1, 2]", "format": "json"}).json()
    assert not result["ok"] and "doesn't contain a show" in result["errors"][0]["message"]


def test_format(client):
    result = client.post("/api/format", json={"show": _show({"type": "memo", "id": "m"}), "format": "yaml"}).json()
    assert result["valid"] and "type: memo" in result["text"]


def test_format_invalid_show_still_writes(client):
    show = _show({"type": "wait", "id": "w", "duration": "soon"})
    result = client.post("/api/format", json={"show": show, "format": "json"}).json()
    assert not result["valid"] and '"soon"' in result["text"]


def test_export_qlab(client):
    show = _show({"type": "memo", "id": "m", "number": "1", "name": "Hello"})
    result = client.post("/api/export/qlab", json={"show": show}).json()
    assert 'tell application id "com.figure53.QLab.5"' in result["script"]
    assert result["filename"] == "Test.applescript"
    assert isinstance(result["setup_sheet"], list) and isinstance(result["warnings"], list)


def test_errors_and_warnings_name_the_cue(client):
    show = _show(
        {"type": "memo", "id": "m", "number": "4", "name": "Doors", "color": "#123456"},
        {"type": "wait", "id": "w", "name": "Hold", "duration": "soon"},
    )
    [error] = client.post("/api/check", json={"show": show}).json()["errors"]
    assert error["cue"] == 'wait cue "Hold"' and error["cue_id"] == "w"

    show["cue_lists"][0]["cues"].pop()
    [warning] = client.post("/api/export/qlab", json={"show": show}).json()["warnings"]
    assert warning["cue"] == 'cue 4 "Doors"' and warning["cue_id"] == "m"
    assert warning["message"].startswith("QLab has no color '#123456'")


def test_export_qlab_refuses_invalid(client):
    show = _show({"type": "stop", "id": "s", "target": "ghost"})
    response = client.post("/api/export/qlab", json={"show": show})
    assert response.status_code == 422
    assert response.json()["errors"][0]["cue_id"] == "s"


def test_serves_frontend(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>cute</title>")
    client = TestClient(create_app(static_dir=tmp_path))
    assert "cute" in client.get("/").text
    assert client.get("/api/config").status_code == 200
