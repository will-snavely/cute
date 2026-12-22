import json
from pathlib import Path

from cute.cli import main

EXAMPLE = Path(__file__).parent.parent / "examples" / "basic.yaml"


def test_validate_ok(capsys):
    assert main(["validate", str(EXAMPLE)]) == 0
    assert "ok (1 cue lists, 6 cues)" in capsys.readouterr().out


def test_validate_names_the_cue(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "cue_lists:\n  - name: Main\n    cues:\n"
        "      - {type: memo, number: 1}\n"
        "      - {type: wait, number: 2, name: Hold, duration: soon}\n"
        "      - {type: wait, name: Breath, duration: later}\n"
        "      - {type: wait, duration: never}\n"
    )
    assert main(["validate", str(bad)]) == 1
    err = capsys.readouterr().err
    assert 'cue 2 "Hold": duration: cannot read \'soon\'' in err
    assert 'wait cue "Breath": duration:' in err
    assert "wait cue (4th in list 'Main'): duration:" in err


def test_validate_falls_back_to_the_path(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("cue_lists: []\naudio: {outputs: [{id: main, channels: lots}]}\n")
    assert main(["validate", str(bad)]) == 1
    assert "audio.outputs[0].channels" in capsys.readouterr().err


def test_convert_to_json(tmp_path):
    out = tmp_path / "show.json"
    assert main(["convert", str(EXAMPLE), str(out)]) == 0
    assert json.loads(out.read_text())["title"] == "Example show"
