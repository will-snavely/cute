import pytest
from pydantic import ValidationError

from cute.export.qlab import build_plan
from cute.lighting import cue_changes, dmx_values, fixture_dmx, tracked_looks
from cute.model import LightCue, Rig, Show
from cute.model.show import DEFER_CHECKS

RIG = {
    "fixture_types": [{"id": "mover", "channels": ["intensity", "pan", "pan_fine", "tilt", "tilt_fine", "red", "green", "blue"]}],
    "fixtures": [
        {"id": "f1", "address": 1},
        {"id": "f2", "address": "1/2"},
        {"id": "led", "type": "rgb", "address": "2/10"},
        {"id": "m1", "type": "mover", "address": "1/101"},
    ],
    "groups": [{"id": "front", "fixtures": ["f1", "f2"]}],
}


def show(cues, rig=RIG, defer=False):
    data = {"cute": 1, "rig": rig, "cue_lists": [{"id": "main", "cues": cues}]}
    return Show.model_validate(data, context={DEFER_CHECKS: True} if defer else None)


def test_addresses_are_normalized():
    rig = Rig.model_validate(RIG)
    assert [f.address for f in rig.fixtures] == ["1/1", "1/2", "2/10", "1/101"]
    assert rig.channels(rig.fixture("led")) == ("red", "green", "blue")
    assert [f.id for f in rig.resolve("front")] == ["f1", "f2"]
    assert rig.resolve("nope") == []


@pytest.mark.parametrize(
    "rig, message",
    [
        ({"fixtures": [{"id": "a", "address": 1}, {"id": "b", "type": "rgb", "address": 3}, {"id": "c", "type": "rgb", "address": 4}]}, "overlap"),
        ({"fixtures": [{"id": "a", "type": "rgbw", "address": 510}]}, "runs past 512"),
        ({"fixtures": [{"id": "a", "type": "spot"}]}, "unknown type 'spot'"),
        ({"groups": [{"id": "g", "fixtures": ["x"]}]}, "unknown fixture 'x'"),
        ({"fixtures": [{"id": "a"}], "groups": [{"id": "a"}]}, "share the id 'a'"),
        ({"fixture_types": [{"id": "rgb", "channels": ["red"]}]}, "built in"),
        ({"fixture_types": [{"id": "t", "channels": ["pan_fine"]}]}, "pan_fine without pan"),
        ({"fixtures": [{"id": "a", "channel": 1}, {"id": "b", "channel": 1}]}, "console channel 1"),
        ({"fixtures": [{"id": "a", "address": "1/513"}]}, "1-512"),
    ],
)
def test_rig_problems(rig, message):
    with pytest.raises(ValidationError, match=message):
        Rig.model_validate(rig)


def test_light_cue_values():
    cue = LightCue.model_validate({"levels": {"front": "80%", "m1": {"pan": 25, "color": "#FF8000"}}, "dmx": {"300": 255}})
    assert cue.levels["front"] == 80
    assert cue.dmx == {"1/300": 255}
    assert cue.duration == 3
    with pytest.raises(ValidationError, match="expected #rrggbb"):
        LightCue.model_validate({"levels": {"m1": {"color": "orange"}}})
    with pytest.raises(ValidationError, match="expected a number"):
        LightCue.model_validate({"levels": {"m1": {"pan": "left"}}})
    with pytest.raises(ValidationError):
        LightCue.model_validate({"levels": {"f1": 120}})


def test_fixture_levels_win_over_groups():
    rig = Rig.model_validate(RIG)
    cue = LightCue.model_validate({"levels": {"f1": 30, "front": 80}})
    assert cue_changes(rig, cue) == {"f1": {"intensity": 30}, "f2": {"intensity": 80}}


def test_cues_track():
    s = show([
        {"type": "light", "id": "a", "levels": {"front": 80, "led": {"intensity": 50, "color": "#ff0000"}}},
        {"type": "memo", "id": "m"},
        {"type": "group", "id": "g", "cues": [{"type": "light", "id": "b", "levels": {"f2": 0}, "dmx": {"1/300": 9}}]},
        {"type": "light", "id": "c", "levels": {"led": {"color": "#0000ff"}}},
    ])
    rig = s.rig
    looks = tracked_looks(rig, s.cue_lists[0].cues)
    assert [look.cue.id for look in looks] == ["a", "b", "c"]
    assert looks[0].state["f2"] == {"intensity": 80}
    assert looks[1].state["f1"] == {"intensity": 80}  # tracked
    assert looks[1].state["f2"] == {"intensity": 0}
    assert looks[2].dmx == {"1/300": 9}  # raw values track too
    assert looks[2].state["led"]["intensity"] == 50
    assert looks[2].state["led"]["blue"] == 100
    values = looks[2].values(rig)
    assert values[(1, 1)] == 204  # 80%
    assert values[(1, 2)] == 0
    assert [values[(2, a)] for a in (10, 11, 12)] == [0, 0, 128]  # blue at half: virtual intensity 50
    assert values[(1, 300)] == 9


def test_dmx_home_values_and_16_bit():
    rig = Rig.model_validate(RIG)
    mover = rig.fixture("m1")
    # Nothing set: dark, pan/tilt centered, color white.
    assert fixture_dmx(rig, mover, {}) == [0, 128, 0, 128, 0, 255, 255, 255]
    assert fixture_dmx(rig, mover, {"pan": 25})[1:3] == [64, 0]  # 16383.75 -> 16384
    assert fixture_dmx(rig, mover, {"intensity": 100, "pan": 100, "tilt": 0}) == [255, 255, 255, 0, 0, 255, 255, 255]
    # An RGB fixture with no intensity set is dark whatever its color.
    assert fixture_dmx(rig, rig.fixture("led"), {"red": 100}) == [0, 0, 0]
    # Unpatched fixtures send nothing.
    rig2 = Rig.model_validate({"fixtures": [{"id": "x"}]})
    assert dmx_values(rig2, {"x": {"intensity": 100}}) == {}


def test_cmy_fixtures_get_color_as_cmy():
    rig = Rig.model_validate({
        "fixture_types": [{"id": "cmy", "channels": ["intensity", "cyan", "magenta", "yellow"]}],
        "fixtures": [{"id": "s", "type": "cmy", "address": 1}],
    })
    cue = LightCue.model_validate({"levels": {"s": {"color": "#ff0000"}}})
    assert cue_changes(rig, cue)["s"] == {"cyan": 0, "magenta": 100, "yellow": 100}


def test_show_checks_unknown_targets_and_warns_about_missing_attributes():
    s = show([
        {"type": "light", "id": "a", "number": 1, "levels": {"ghost": 50, "front": {"color": "#ff0000", "pan": 10}}},
    ], defer=True)
    assert s.problems() == ["cue 1 sets levels on unknown fixture or group 'ghost'"]
    assert s.issues()[0].field == "levels"
    assert s.warnings() == [
        "cue 1 sets color on 'front', which has no color",
        "cue 1 sets pan on 'front', which has no pan",
    ]
    with pytest.raises(ValidationError, match="unknown fixture or group 'ghost'"):
        show([{"type": "light", "levels": {"ghost": 50}}])


def test_round_trip_keeps_the_written_form():
    s = show([{"type": "light", "id": "a", "levels": {"front": 80, "m1": {"pan": 25}}, "up": 2}])
    data = s.model_dump(mode="json", exclude_defaults=True)
    cue = data["cue_lists"][0]["cues"][0]
    assert cue["levels"] == {"front": 80, "m1": {"pan": 25}}
    assert cue["up"] == 2
    assert data["rig"]["fixtures"][0] == {"id": "f1", "address": "1/1"}


def test_qlab_export_makes_a_memo_and_warns():
    s = show([{"type": "light", "id": "a", "number": 5, "name": "Sunset", "levels": {"front": 80}}])
    plan = build_plan(s)
    assert any("memo" in str(step) for step in plan.steps)
    assert any("light cues aren't exported to QLab" in w for w in plan.warnings)
    assert 'cue 5 "Sunset"' in plan.warnings[0]
