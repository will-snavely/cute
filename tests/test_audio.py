import math
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

import cutey
from cutey import AudioCue, AudioOutput, AudioSetup, CueList, FadeCue, MemoCue, Show
from cutey.model import default_matrix
from cutey.units import Level

EXAMPLE = Path(__file__).parent.parent / "examples" / "audio.yaml"
level = TypeAdapter(Level)


def make_show(*cues, outputs=None):
    outputs = outputs or [AudioOutput(id="mains", channels=["L", "R"]), AudioOutput(id="sub")]
    return Show(audio=AudioSetup(outputs=outputs), cue_lists=[CueList(cues=list(cues))])


# --- levels ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "db"),
    [(0, 0.0), (-6, -6.0), ("-6dB", -6.0), ("-6 db", -6.0), ("+3", 3.0), ("-inf", -math.inf),
     ("-inf dB", -math.inf), (float("-inf"), -math.inf)],
)
def test_level_parses(value, db):
    assert level.validate_python(value) == db


@pytest.mark.parametrize("bad", ["loud", "inf", float("nan"), True, 80])
def test_level_rejects(bad):
    with pytest.raises(ValidationError):
        level.validate_python(bad)


def test_level_hints_at_percent_mistake():
    with pytest.raises(ValidationError, match="not percent"):
        level.validate_python(80)


def test_level_dumps_inf_as_string():
    assert level.dump_python(-math.inf, mode="json") == "-inf"
    assert level.dump_python(-6.0, mode="json") == -6


# --- outputs and devices -----------------------------------------------------


def test_example_loads_and_round_trips():
    show = cutey.load(EXAMPLE)
    assert [o.id for o in show.audio.outputs] == ["mains", "sub", "fx"]
    assert show.audio.output("fx").channels == ["1", "2", "3", "4"]
    assert cutey.loads(cutey.dumps(show)) == show
    assert cutey.loads(cutey.dumps(show, "json"), "json") == show


def test_device_routes_resolve():
    show = cutey.load(EXAMPLE)
    routes = show.audio.device_routes(show.audio.devices[0])
    assert routes[("mains", "L")] == [1]
    assert routes[("mains", "R")] == [2]
    assert routes[("sub", "1")] == [3]
    assert routes[("fx", "4")] == [8]


def test_single_channel_route_to_several_device_channels():
    setup = AudioSetup(
        outputs=[AudioOutput(id="mains", channels=["L", "R"])],
        devices=[{"id": "d", "routes": {"mains.L": [1, 5]}}],
    )
    assert setup.device_routes(setup.devices[0]) == {("mains", "L"): [1, 5]}


@pytest.mark.parametrize(
    ("routes", "message"),
    [
        ({"nope": 1}, "unknown audio output 'nope'"),
        ({"mains.C": 1}, "has no channel 'C'"),
        ({"mains": 1}, "needs one device channel for each of its 2 channels"),
        ({"mains": [1, 2, 3]}, "needs one device channel for each"),
    ],
)
def test_bad_device_routes(routes, message):
    with pytest.raises(ValidationError, match=message):
        AudioSetup(
            outputs=[AudioOutput(id="mains", channels=["L", "R"])],
            devices=[{"id": "d", "routes": routes}],
        )


def test_output_names_cannot_contain_dots():
    with pytest.raises(ValidationError):
        AudioOutput(id="main.s")


def test_duplicate_outputs_rejected():
    with pytest.raises(ValidationError, match="duplicate audio output id 'a'"):
        AudioSetup(outputs=[AudioOutput(id="a"), AudioOutput(id="a")])


# --- audio cues --------------------------------------------------------------


def test_send_shorthand_and_dump():
    cue = AudioCue(file="a.wav", outputs={"mains": -6, "sub": {"level": 0, "matrix": {"1": {1: 0}}}})
    assert cue.outputs["mains"].level == -6
    data = cue.model_dump(mode="json", exclude_defaults=True)
    assert data["outputs"]["mains"] == -6
    assert data["outputs"]["sub"] == {"level": 0, "matrix": {"1": {"1": 0}}}


def test_end_must_follow_start():
    with pytest.raises(ValidationError, match="end must be after start"):
        AudioCue(file="a.wav", start=5, end=2)


def test_unknown_output_rejected():
    with pytest.raises(ValidationError, match="unknown audio output 'surround'"):
        make_show(AudioCue(file="a.wav", outputs={"surround": 0}))


def test_matrix_channel_checked():
    with pytest.raises(ValidationError, match="has no channel 'C'"):
        make_show(AudioCue(file="a.wav", outputs={"mains": {"matrix": {"C": {1: 0}}}}))


def test_matrix_file_channel_checked():
    with pytest.raises(ValidationError, match="above 1"):
        make_show(AudioCue(file="a.wav", file_channels=1, outputs={"mains": {"matrix": {"L": {2: 0}}}}))


# --- default routing ---------------------------------------------------------


def test_default_matrix_mono_file_to_stereo():
    assert default_matrix(1, ["L", "R"]) == {"L": {1: 0.0}, "R": {1: 0.0}}


def test_default_matrix_stereo_to_mono_sums():
    assert default_matrix(2, ["1"]) == {"1": {1: -3.0, 2: -3.0}}


def test_default_matrix_pairs_in_order():
    assert default_matrix(2, ["L", "R"]) == {"L": {1: 0.0}, "R": {2: 0.0}}
    assert default_matrix(6, ["L", "R"]) == {"L": {1: 0.0}, "R": {2: 0.0}}
    assert default_matrix(2, ["1", "2", "3", "4"]) == {"1": {1: 0.0}, "2": {2: 0.0}}


def test_matrix_for_needs_channel_count():
    output = AudioOutput(id="mains", channels=["L", "R"])
    cue = AudioCue(file="a.wav", outputs={"mains": 0})
    with pytest.raises(ValueError, match="channel count"):
        cue.matrix_for(output)
    assert cue.matrix_for(output, file_channels=2) == {"L": {1: 0.0}, "R": {2: 0.0}}


# --- fades -------------------------------------------------------------------


def test_fade_only_sets_what_is_given():
    fade = FadeCue(target="x", level="-inf")
    assert fade.outputs == {}
    assert fade.level == -math.inf


def test_fade_must_target_audio_or_group():
    with pytest.raises(ValidationError, match="can only fade an audio, video, image or group cue"):
        make_show(MemoCue(id="m"), FadeCue(target="m"))


def test_fade_outputs_checked():
    with pytest.raises(ValidationError, match="unknown audio output 'nope'"):
        make_show(AudioCue(id="a", file="a.wav"), FadeCue(target="a", outputs={"nope": -6}))
