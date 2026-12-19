import json
from pathlib import Path

from cutey.cli import main

EXAMPLE = Path(__file__).parent.parent / "examples" / "basic.yaml"


def test_validate_ok(capsys):
    assert main(["validate", str(EXAMPLE)]) == 0
    assert "ok (1 cue lists, 6 cues)" in capsys.readouterr().out


def test_validate_reports_location(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("cue_lists:\n  - cues:\n      - type: wait\n        duration: soon\n")
    assert main(["validate", str(bad)]) == 1
    assert "cue_lists[0].cues[0].wait.duration" in capsys.readouterr().err


def test_convert_to_json(tmp_path):
    out = tmp_path / "show.json"
    assert main(["convert", str(EXAMPLE), str(out)]) == 0
    assert json.loads(out.read_text())["title"] == "Example show"
