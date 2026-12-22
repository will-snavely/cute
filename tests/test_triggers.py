from pathlib import Path

import pytest
from pydantic import ValidationError

import cute
from cute import CueList, CueTrigger, MemoCue, Show
from cute.model import GroupCue, HotkeyTrigger, MidiTrigger, TimecodeSettings, WallClockTrigger
from cute.model.triggers import OscTrigger, TimecodeTrigger, ValueRange
from cute.export.qlab import build_plan

EXAMPLE = Path(__file__).parent.parent / "examples" / "triggers.yaml"


def show_of(*cues, **list_kw):
    return Show(cue_lists=[CueList(id="main", cues=list(cues), **list_kw)])


def test_example_loads_and_round_trips():
    show = cute.load(EXAMPLE)
    thunder = show.find("thunder")
    assert [t.type for t in thunder.triggers] == ["hotkey", "midi", "osc"]
    assert thunder.retrigger == "restart"
    assert show.cue_lists[0].timecode.drop_frame
    assert show.warnings() == []
    assert cute.loads(cute.dumps(show)) == show
    assert cute.loads(cute.dumps(show, "json"), "json") == show


# --- hotkeys -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "normal"),
    [("T", "t"), ("Shift+T", "shift+t"), ("cmd+shift+1", "shift+cmd+1"),
     ("option+F5", "alt+f5"), ("space", "space"), ("control + plus", "ctrl+plus"), (5, "5")],
)
def test_hotkeys_normalize(key, normal):
    assert HotkeyTrigger(key=key).key == normal


@pytest.mark.parametrize("bad", ["", "shift+", "hyper+a", "banana", "shift+banana"])
def test_bad_hotkeys(bad):
    with pytest.raises(ValidationError):
        HotkeyTrigger(key=bad)


# --- MIDI --------------------------------------------------------------------


def test_midi_matches():
    t = MidiTrigger(message="note_on", channel=1, note=60, velocity={"min": 1})
    assert t.velocity == ValueRange(min=1)
    assert MidiTrigger(message="control_change", controller="any").controller == "any"
    assert MidiTrigger(message="pitch_bend", value=16000).value == 16000


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"message": "note_on"}, "needs 'note'"),
        ({"message": "program_change", "program": 1, "note": 3}, "doesn't take 'note'"),
        ({"message": "note_on", "note": 128}, "'note' must be 0-127"),
        ({"message": "note_on", "note": {"min": 10, "max": 200}}, "0-127"),
        ({"message": "note_on", "note": {"min": 10, "max": 5}}, "max must be at least min"),
        ({"message": "note_on", "note": 60, "channel": 17}, "less than or equal to 16"),
        ({"message": "sysex"}, "Input should be"),
    ],
)
def test_bad_midi(fields, message):
    with pytest.raises(ValidationError, match=message):
        MidiTrigger(**fields)


# --- timecode and wall clock -------------------------------------------------


def test_timecode_normalized():
    assert TimecodeTrigger(time="1:00:05;12").time == "01:00:05:12"


@pytest.mark.parametrize("bad", ["01:00:05", "25:00:00:00", "01:60:00:00", "soon"])
def test_bad_timecode(bad):
    with pytest.raises(ValidationError):
        TimecodeTrigger(time=bad)


def test_timecode_settings():
    assert TimecodeSettings(fps=25).frames_per_second == 25
    assert TimecodeSettings(fps=29.97, drop_frame=True).frames_per_second == 30
    with pytest.raises(ValidationError, match="drop_frame only applies"):
        TimecodeSettings(fps=25, drop_frame=True)
    with pytest.raises(ValidationError, match="fps must be one of"):
        TimecodeSettings(fps=60)


def test_timecode_trigger_needs_list_settings():
    with pytest.raises(ValidationError, match="has no timecode settings"):
        show_of(MemoCue(number="1", triggers=[{"type": "timecode", "time": "00:00:01:00"}]))


def test_timecode_frames_checked_against_fps():
    with pytest.raises(ValidationError, match="more frames than 25 fps allows"):
        show_of(MemoCue(number="1", triggers=[{"type": "timecode", "time": "00:00:01:25"}]),
                timecode={"fps": 25})


def test_wall_clock():
    t = WallClockTrigger(time="7:05", days=["Monday", "fri"])
    assert (t.time, t.days) == ("07:05:00", ["mon", "fri"])
    assert WallClockTrigger(time="19:25:30").days is None
    for bad in ["24:00", "7pm", "12:60"]:
        with pytest.raises(ValidationError):
            WallClockTrigger(time=bad)
    with pytest.raises(ValidationError, match="unknown day"):
        WallClockTrigger(time="12:00", days=["someday"])


def test_osc_address_must_start_with_slash():
    assert OscTrigger(address="/go").address == "/go"
    with pytest.raises(ValidationError):
        OscTrigger(address="go")


# --- cue triggers and loops --------------------------------------------------


def test_cue_trigger_defaults():
    t = CueTrigger(cue="x")
    assert (t.event, t.offset) == ("end", 0)


def test_cue_trigger_must_reference_a_cue():
    with pytest.raises(ValidationError, match="unknown cue 'nope'"):
        show_of(MemoCue(number="1", triggers=[CueTrigger(cue="nope")]))
    with pytest.raises(ValidationError, match="on itself"):
        show_of(MemoCue(id="a", triggers=[CueTrigger(cue="a")]))
    with pytest.raises(ValidationError, match="unknown cue 'main'"):  # a list isn't a cue
        show_of(MemoCue(number="1", triggers=[CueTrigger(cue="main")]))


def test_loop_through_triggers_warns():
    show = show_of(
        MemoCue(id="a", number="1", triggers=[CueTrigger(cue="b")]),
        MemoCue(id="b", number="2", triggers=[CueTrigger(cue="a")]),
    )
    [warning] = show.warnings()
    assert "loop" in warning and "cue 1" in warning and "cue 2" in warning


def test_loop_through_continue_and_trigger_warns():
    show = show_of(
        MemoCue(id="a", number="1", continue_mode="auto_continue", triggers=[CueTrigger(cue="b")]),
        MemoCue(id="b", number="2"),
    )
    assert len(show.warnings()) == 1


def test_continue_chain_without_loop_is_fine():
    show = show_of(
        MemoCue(id="a", continue_mode="auto_continue"),
        MemoCue(id="b", continue_mode="auto_follow"),
        GroupCue(id="g", cues=[MemoCue(id="c", continue_mode="auto_continue"), MemoCue(id="d")]),
        MemoCue(id="e", triggers=[CueTrigger(cue="d")]),
    )
    assert show.warnings() == []


def test_cli_validate_prints_warnings(tmp_path, capsys):
    from cute.cli import main

    path = tmp_path / "loop.yaml"
    path.write_text(
        "cue_lists:\n- cues:\n"
        "  - {type: memo, id: a, triggers: [{type: cue, cue: b}]}\n"
        "  - {type: memo, id: b, triggers: [{type: cue, cue: a}]}\n"
    )
    assert main(["validate", str(path)]) == 0
    assert "warning: these cues start each other in a loop" in capsys.readouterr().out


# --- QLab export -------------------------------------------------------------


def test_qlab_warns_about_triggers_and_settings():
    plan = build_plan(cute.load(EXAMPLE))
    text = "\n".join(plan.warnings)
    assert "timecode settings aren't exported" in text
    assert 'cue 10 "Thunder (spot effect)": triggers (hotkey, midi, osc) aren\'t exported' in text
    assert 'cue 10 "Thunder (spot effect)": retrigger isn\'t exported' in text
    assert 'cue 2 "House to half": QLab can\'t wait after an auto-follow' in text


def test_qlab_keeps_post_wait_with_auto_continue():
    plan = build_plan(cute.load(EXAMPLE))
    from cute.export.qlab.plan import SetProperty

    post_waits = {s.var: s.value for s in plan.steps if isinstance(s, SetProperty) and s.prop == "post_wait"}
    assert post_waits == {"c1": 3}
