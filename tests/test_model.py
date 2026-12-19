from pathlib import Path

import pytest
from pydantic import ValidationError

import cutey
from cutey import (
    ContinueMode,
    CueList,
    GroupCue,
    MemoCue,
    Show,
    StopCue,
    WaitCue,
)

EXAMPLES = Path(__file__).parent.parent / "examples"


def test_example_loads():
    show = cutey.load(EXAMPLES / "basic.yaml")
    assert [c.id for c in show.walk()] == [
        "house-open",
        "preshow",
        "preshow-note",
        "preshow-wait",
        "stop-preshow",
        "top-of-show",
    ]
    wait = show.find("preshow-wait")
    assert isinstance(wait, WaitCue) and wait.duration == 150
    stop = show.find("stop-preshow")
    assert stop.continue_mode is ContinueMode.AUTO_CONTINUE
    assert show.find("top-of-show").extension("qlab") == {
        "note": "Vendor data rides along untouched."
    }


@pytest.mark.parametrize("fmt", ["yaml", "json"])
def test_round_trip(fmt):
    show = cutey.load(EXAMPLES / "basic.yaml")
    again = cutey.loads(cutey.dumps(show, fmt), fmt)
    assert again == show


def test_dump_leaves_out_defaults_but_keeps_type_and_id():
    show = Show(cue_lists=[CueList(id="main", cues=[MemoCue(id="a")])])
    data = cutey.io.to_data(show)
    assert data == {"cutey": 1, "cue_lists": [{"id": "main", "cues": [{"type": "memo", "id": "a"}]}]}


@pytest.mark.parametrize(
    ("text", "fmt"),
    [
        ("cutey: 1\ncue_lists: [{cues: [{type: memo, number: 1.10}]}]", "yaml"),
        ('{"cue_lists": [{"cues": [{"type": "memo", "number": 1.10}]}]}', "json"),
    ],
)
def test_unquoted_cue_number_keeps_trailing_zero(text, fmt):
    show = cutey.loads(text, fmt)
    assert next(show.walk()).number == "1.10"


def test_built_in_code():
    show = Show(
        title="Coded",
        cue_lists=[
            CueList(
                cues=[
                    GroupCue(id="g", cues=[MemoCue(number="1"), WaitCue(duration="3s")]),
                    StopCue(number="2", target="g", continue_mode="auto_continue"),
                ]
            )
        ],
    )
    assert len(list(show.walk())) == 4
    assert "continue: auto_continue" in cutey.dumps(show)


def test_unknown_field_rejected():
    with pytest.raises(ValidationError, match="unknown field.*'nmae'"):
        MemoCue(nmae="typo")


def test_extension_field_allowed():
    cue = MemoCue(**{"x-eos": {"cue": 5}})
    assert cue.extensions == {"eos": {"cue": 5}}


def test_unknown_cue_type_rejected():
    with pytest.raises(ValidationError):
        cutey.loads("cue_lists: [{cues: [{type: hologram}]}]")


def test_duplicate_ids_rejected():
    with pytest.raises(ValidationError, match="duplicate id 'a'"):
        Show(cue_lists=[CueList(cues=[MemoCue(id="a"), MemoCue(id="a")])])


def test_duplicate_numbers_rejected():
    with pytest.raises(ValidationError, match="cue number '1' is used twice"):
        Show(cue_lists=[CueList(cues=[MemoCue(number="1")]), CueList(cues=[MemoCue(number="1")])])


def test_missing_target_rejected():
    with pytest.raises(ValidationError, match="targets unknown id 'nope'"):
        Show(cue_lists=[CueList(cues=[StopCue(number="1", target="nope")])])


def test_self_target_rejected():
    with pytest.raises(ValidationError, match="targets itself"):
        Show(cue_lists=[CueList(cues=[StopCue(id="s", target="s")])])


def test_target_can_be_cue_list():
    show = Show(cue_lists=[CueList(id="list", cues=[StopCue(target="list")])])
    assert show.problems() == []


def test_problems_after_in_place_change():
    show = Show(cue_lists=[CueList(cues=[MemoCue(id="a")])])
    show.cue_lists[0].cues.append(MemoCue(id="a"))
    assert show.problems() == ["duplicate id 'a'"]


def test_schema_is_generated():
    schema = cutey.json_schema()
    assert schema["title"] == "Show"
    assert "MemoCue" in schema["$defs"]
    assert schema["$defs"]["MemoCue"]["patternProperties"] == {"^x-": {}}
