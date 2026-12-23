"""The web service's JSON entry point, as the browser (Pyodide) calls it."""

import base64
import io
import json
import subprocess
import sys
import zipfile

from cute.web import service


def _call(name, **args):
    return json.loads(service.call(name, json.dumps(args)))


SHOW = {"cute": 1, "title": "T", "cue_lists": [{"id": "main", "cues": [{"type": "memo", "id": "m"}]}]}


def test_call_check_and_format():
    assert _call("check", show=SHOW)["ok"]
    assert "type: memo" in _call("format", show=SHOW, format="yaml")["text"]
    assert "properties" in _call("schema")


def test_call_export():
    assert "com.figure53.QLab.5" in _call("export_qlab", show=SHOW)["script"]
    bad = {**SHOW, "cue_lists": [{"id": "main", "cues": [{"type": "stop", "id": "s", "target": "x"}]}]}
    result = _call("export_qlab", show=bad)
    assert "script" not in result and result["errors"][0]["cue_id"] == "s"


def test_call_export_qlc():
    lit = {**SHOW, "rig": {"fixtures": [{"id": "a", "type": "rgb", "address": 1}]},
           "cue_lists": [{"id": "main", "cues": [{"type": "light", "id": "l", "levels": {"a": 100}, "pre_wait": 1}]}]}
    result = _call("export_qlc", show=lit)
    assert result["filename"] == "T (QLC+).zip"
    assert result["files"] == ["T.qxw", "cute-rgb.qxf"]
    names = zipfile.ZipFile(io.BytesIO(base64.b64decode(result["archive"]))).namelist()
    assert names == result["files"]
    assert result["warnings"][0]["cue_id"] == "l"
    bad = {**SHOW, "cue_lists": [{"id": "main", "cues": [{"type": "stop", "id": "s", "target": "x"}]}]}
    assert "archive" not in _call("export_qlc", show=bad)


def test_service_does_not_need_the_web_server():
    """The browser has no FastAPI: importing the service mustn't pull it in."""
    code = "import sys, cute.web.service; print('fastapi' in sys.modules, 'uvicorn' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.split() == ["False", "False"]
