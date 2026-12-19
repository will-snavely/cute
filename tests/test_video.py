from pathlib import Path

import pytest
from pydantic import ValidationError

import cutey
from cutey import AudioCue, CueList, FadeCue, ImageCue, Show, VideoCue
from cutey.export.qlab import build_plan
from cutey.export.qlab.plan import Enum, MakeCue, SetLevel, SetProperty
from cutey.model import Scale, VideoSetup
from cutey.model.audio import AudioOutput, AudioSetup

EXAMPLES = Path(__file__).parent.parent / "examples"
TEST_SHOW = EXAMPLES / "qlab-video-test" / "show.yaml"
STAGES = {"stages": [{"id": "main", "width": 1920, "height": 1080},
                     {"id": "cyc", "width": 3840, "height": 1080}]}


def show_of(*cues, video=None, audio=None):
    return Show(video=video or STAGES, audio=audio or AudioSetup(),
                cue_lists=[CueList(id="main", cues=list(cues))])


def props(plan, var):
    return {s.prop: s.value for s in plan.steps if isinstance(s, SetProperty) and s.var == var}


# --- stages and displays -----------------------------------------------------


def test_examples_load_and_round_trip():
    for path in (EXAMPLES / "video.yaml", TEST_SHOW):
        show = cutey.load(path)
        assert cutey.loads(cutey.dumps(show)) == show
        assert cutey.loads(cutey.dumps(show, "json"), "json") == show


def test_display_regions():
    setup = VideoSetup(**STAGES, displays=[
        {"id": "left", "stage": "cyc", "region": {"width": 1920, "height": 1080}},
        {"id": "right", "stage": "cyc", "region": {"x": 1920, "width": 1920, "height": 1080}},
    ])
    assert setup.displays[1].region.x == 1920


@pytest.mark.parametrize(
    ("displays", "message"),
    [
        ([{"id": "d", "stage": "nope"}], "unknown stage 'nope'"),
        ([{"id": "d", "stage": "main", "region": {"x": 100, "width": 1920, "height": 1080}}],
         "region goes outside stage 'main'"),
        ([{"id": "d", "stage": "main"}, {"id": "d", "stage": "cyc"}], "duplicate display id 'd'"),
    ],
)
def test_bad_displays(displays, message):
    with pytest.raises(ValidationError, match=message):
        VideoSetup(**STAGES, displays=displays)


def test_stage_for_defaults_to_first():
    setup = VideoSetup(**STAGES)
    assert setup.stage_for(None).id == "main"
    assert setup.stage_for("cyc").id == "cyc"


# --- cues --------------------------------------------------------------------


def test_visual_defaults():
    cue = ImageCue(file="a.png")
    assert (cue.opacity, cue.fit, cue.position.x, cue.scale.x, cue.layer) == (100, "fit", 0, 1, None)


def test_opacity_accepts_percent_strings():
    assert ImageCue(file="a.png", opacity="40%").opacity == 40
    with pytest.raises(ValidationError):
        ImageCue(file="a.png", opacity=150)


def test_scale_shorthand_and_dump():
    assert ImageCue(file="a.png", scale=2).scale == Scale(x=2, y=2)
    data = ImageCue(file="a.png", scale=2).model_dump(mode="json", exclude_defaults=True)
    assert data["scale"] == 2
    data = ImageCue(file="a.png", scale={"x": 1, "y": 0.5}).model_dump(mode="json", exclude_defaults=True)
    assert data["scale"] == {"y": 0.5}
    with pytest.raises(ValidationError):
        ImageCue(file="a.png", scale=0)


def test_layer_range():
    with pytest.raises(ValidationError):
        ImageCue(file="a.png", layer=1001)


def test_video_cue_has_playback_and_visual_fields():
    cue = VideoCue(file="a.mov", loop=True, opacity=50, hold_last_frame=True, outputs={"mains": -6})
    assert cue.loop and cue.opacity == 50 and cue.outputs["mains"].level == -6


def test_image_cue_has_no_playback_fields():
    with pytest.raises(ValidationError, match="unknown field"):
        ImageCue(file="a.png", loop=True)


def test_unknown_stage_rejected():
    with pytest.raises(ValidationError, match="unknown stage 'nope'"):
        show_of(ImageCue(number="1", file="a.png", stage="nope"))


def test_fade_fields_must_suit_target():
    with pytest.raises(ValidationError, match="fades sound or rate, but its target has no sound"):
        show_of(ImageCue(id="i", file="a.png"), FadeCue(number="2", target="i", level=-6))
    with pytest.raises(ValidationError, match="fades the picture, but its target has none"):
        show_of(AudioCue(id="a", file="a.wav"), FadeCue(number="2", target="a", opacity=0))
    show_of(VideoCue(id="v", file="a.mov"), FadeCue(target="v", opacity=0, level=-6))


# --- QLab export -------------------------------------------------------------


def test_images_become_qlab_video_cues():
    plan = build_plan(show_of(ImageCue(file="a.png")))
    assert [s.qtype for s in plan.steps if isinstance(s, MakeCue)] == ["image"]
    from cutey.export.qlab.applescript import render

    assert 'make type "video"' in render(plan)


def test_visual_properties_converted():
    cue = ImageCue(file="a.png", stage="cyc", layer=10, opacity=25, fit="none",
                   position={"x": 100, "y": 50}, scale={"x": 2, "y": 1})
    p = props(build_plan(show_of(cue)), "c1")
    assert p["stage"] == "cyc"
    assert p["layer"] == 10
    assert p["opacity"] == 0.25
    assert p["fill_stage"] is False and "fill_style" not in p
    assert (p["translation_x"], p["translation_y"]) == (100, -50)  # QLab's y points up
    assert (p["scale_x"], p["scale_y"], p["preserve_aspect_ratio"]) == (2, 1, False)


def test_default_visual_properties_are_minimal():
    p = props(build_plan(show_of(ImageCue(file="a.png"))), "c1")
    assert p["stage"] == "main"
    assert p["fill_stage"] is True and p["fill_style"] == Enum("fit")
    assert not {"layer", "opacity", "translation_x", "scale_x"} & set(p)


def test_stage_name_from_extension():
    video = {"stages": [{"id": "main", "width": 10, "height": 10, "x-qlab": {"stage": "Stage 1"}}]}
    assert props(build_plan(show_of(ImageCue(file="a.png"), video=video)), "c1")["stage"] == "Stage 1"


def test_no_stages_leaves_stage_alone():
    p = props(build_plan(show_of(ImageCue(file="a.png"), video={"stages": []})), "c1")
    assert "stage" not in p


def test_video_sound_uses_patch_levels():
    audio = AudioSetup(outputs=[AudioOutput(id="mains", channels=["L", "R"])])
    plan = build_plan(show_of(VideoCue(file="a.mov", file_channels=2, outputs={"mains": 0}), audio=audio))
    levels = {(s.row, s.column): s.db for s in plan.steps if isinstance(s, SetLevel)}
    assert levels[(1, 1)] == 0 and levels[(2, 2)] == 0


def test_video_hold_and_warnings():
    plan = build_plan(show_of(
        VideoCue(number="1", file="a.mov", hold_last_frame=True, rotation=5),
        ImageCue(number="2", file="a.png", duration=4, fade_in=1),
    ))
    assert props(plan, "c1")["hold_at_end"] is True
    text = "\n".join(plan.warnings)
    assert "cue 1: rotation can't be set" in text
    assert "cue 2: an image's duration" in text
    assert "cue 2: QLab's fade-in/out" in text


def test_fade_picture():
    show = show_of(ImageCue(id="i", file="a.png"),
                   FadeCue(target="i", opacity=0, position={"x": 10, "y": 20}, scale=0.5,
                           rotation=30, mode="relative"))
    p = props(build_plan(show), "c2")
    assert p["do_opacity"] is True and p["opacity"] == 0
    assert p["do_translation"] is True and (p["translation_x"], p["translation_y"]) == (10, -20)
    assert p["do_scale"] is True and p["scale_x"] == 0.5
    assert p["do_rotation"] is True and p["rotation_type"] == 3 and p["rotation"] == -30
    assert p["video_fade_mode"] == Enum("relative") and "audio_fade_mode" not in p


def test_setup_sheet_lists_stages():
    plan = build_plan(cutey.load(EXAMPLES / "video.yaml"))
    sheet = "\n".join(plan.setup_sheet())
    assert "Stage 'cyc' (Cyc), 3840 x 1080:" in sheet
    assert "output 'Projector R' shows the region at 1920,0 sized 1920 x 1080" in sheet
