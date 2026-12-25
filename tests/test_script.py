"""Script cues (RUNTIME.md §4.4): the format, the exports, and the reference engine's stand-in."""

import pytest
from pydantic import ValidationError

from cute.export.qlab import build_plan
from cute.export.qlc import to_qlc
from cute.model import ScriptCue, ScriptLanguage, Show
from cute.model.cues import SCRIPT_MAX_LENGTH
from cute.runtime import run_case

CODE = 'if math.random(2) == 1 then show.start("a") else show.start("b") end\n'


def show(cues):
    return Show.model_validate({"cute": 1, "title": "Test", "cue_lists": [{"id": "main", "cues": cues}]})


def test_a_script_cue_loads_with_luau_by_default():
    s = show([{"type": "script", "id": "pick", "code": CODE}])
    [cue] = s.cue_lists[0].cues
    assert isinstance(cue, ScriptCue)
    assert cue.language is ScriptLanguage.LUAU
    assert cue.code == CODE


def test_a_script_cue_round_trips():
    s = show([{"type": "script", "id": "pick", "number": 3, "code": CODE}])
    data = s.model_dump(mode="json", exclude_defaults=True)
    assert data["cue_lists"][0]["cues"][0] == {"type": "script", "id": "pick", "number": "3", "code": CODE}
    assert Show.model_validate(data) == s


def test_only_luau_is_a_script_language():
    with pytest.raises(ValidationError):
        show([{"type": "script", "id": "pick", "language": "python", "code": "print(1)"}])


def test_a_script_has_a_length_limit():
    show([{"type": "script", "id": "ok", "code": "-" * SCRIPT_MAX_LENGTH}])
    with pytest.raises(ValidationError):
        show([{"type": "script", "id": "long", "code": "-" * (SCRIPT_MAX_LENGTH + 1)}])


def test_the_schema_has_script_cues():
    schema = Show.model_json_schema()
    assert "ScriptCue" in schema["$defs"]
    assert schema["$defs"]["ScriptCue"]["properties"]["code"]["maxLength"] == SCRIPT_MAX_LENGTH


def test_qlab_export_makes_a_memo_and_warns():
    plan = build_plan(show([{"type": "script", "id": "pick", "number": 4, "name": "Pick", "code": CODE}]))
    assert any("memo" in str(step) for step in plan.steps)
    [warning] = [w for w in plan.warnings if "script" in w.lower()]
    assert 'cue 4 "Pick"' in warning


def test_qlc_export_leaves_it_out_with_a_note():
    export = to_qlc(show([{"type": "script", "id": "pick", "code": CODE}]))
    assert any("script cues aren't exported to QLC+" in w for w in export.warnings)


def test_the_reference_engine_ends_a_script_cue_at_once_for_now():
    case = {
        "name": "script stand-in",
        "show": {"cute": 1, "cue_lists": [{"id": "main", "cues": [{"type": "script", "id": "s", "code": CODE}]}]},
        "script": [{"at": 0, "go": "main"}],
    }
    events = [(e["cue"], e["event"]) for e in run_case(case) if "cue" in e and e["event"] != "playhead"]
    assert events == [("s", "start"), ("s", "action"), ("s", "end")]
