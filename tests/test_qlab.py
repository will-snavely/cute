import math
import struct
import wave
from pathlib import Path

import pytest

import cute
from cute import AudioCue, AudioOutput, AudioSetup, CueList, FadeCue, GroupCue, MemoCue, Show, StartCue
from cute.cli import main
from cute.export.qlab import applescript, build_plan, to_applescript
from cute.export.qlab.plan import CueRef, Enum, MediaFile, Move, SetLevel, SetProperty
from cute.media import probe_channels

TEST_SHOW = Path(__file__).parent.parent / "examples" / "qlab-test" / "show.yaml"
SILENT = -math.inf


def show_of(*cues, audio=None):
    return Show(audio=audio or AudioSetup(), cue_lists=[CueList(id="main", cues=list(cues))])


def stereo_setup(**kw):
    return AudioSetup(outputs=[AudioOutput(id="mains", channels=["L", "R"]), AudioOutput(id="sub")], **kw)


def levels(plan, var):
    return {(s.row, s.column): s.db for s in plan.steps if isinstance(s, SetLevel) and s.var == var}


def props(plan, var):
    return {s.prop: s.value for s in plan.steps if isinstance(s, SetProperty) and s.var == var}


# --- structure ---------------------------------------------------------------


def test_cues_are_made_then_targeted_then_placed():
    show = show_of(
        StartCue(id="go", number="1", target="later"),
        GroupCue(id="g", number="2", cues=[MemoCue(id="later", number="2.1")]),
    )
    plan = build_plan(show)
    kinds = [type(s).__name__ for s in plan.steps if type(s).__name__ != "Comment"]
    last_make = max(i for i, k in enumerate(kinds) if k == "MakeCue")
    first_move = kinds.index("Move")
    assert last_make < first_move
    assert props(plan, "c1")["target"] == CueRef("c3")
    moves = [(s.var, s.parent) for s in plan.steps if isinstance(s, Move)]
    assert moves == [("c1", "L1"), ("c2", "L1"), ("c3", "c2")]


def test_unnumbered_cue_clears_qlab_number():
    plan = build_plan(show_of(MemoCue(id="m")))
    assert props(plan, "c1")["number"] == ""


def test_common_properties():
    cue = MemoCue(number="1", name="n", notes="x", color="Red", armed=False, flagged=True,
                  pre_wait=1, post_wait=2, continue_mode="auto_continue")
    p = props(build_plan(show_of(cue)), "c1")
    assert p == {"number": "1", "name": "n", "notes": "x", "color": "red", "armed": False,
                 "flagged": True, "pre_wait": 1, "post_wait": 2, "continue_mode": Enum("auto_continue")}


def test_named_colors_pass_through_and_unknown_ones_warn():
    plan = build_plan(show_of(
        MemoCue(number="1", color="Sky_Blue"),
        MemoCue(number="2", color="hot pink"),
        MemoCue(number="3", color="chartreuse"),
        MemoCue(number="4", color="none"),
    ))
    assert props(plan, "c1")["color"] == "sky blue"
    assert props(plan, "c2")["color"] == "hot pink"
    assert "color" not in props(plan, "c3") and "color" not in props(plan, "c4")
    [warning] = [w for w in plan.warnings if "color" in w]
    assert warning.startswith("cue 3: QLab has no color 'chartreuse'")


def test_hex_color_warns():
    plan = build_plan(show_of(MemoCue(number="1", color="#ff0000")))
    assert "color" not in props(plan, "c1")
    assert any("QLab has no color '#ff0000'" in w for w in plan.warnings)


# --- audio routing -----------------------------------------------------------


def test_default_routing_without_devices():
    cue = AudioCue(file="a.wav", file_channels=2, outputs={"mains": 0, "sub": -6})
    plan = build_plan(show_of(cue, audio=stereo_setup()))
    assert "patch" not in props(plan, "c1")  # the workspace's default patch
    assert levels(plan, "c1") == {
        (0, 1): 0, (1, 1): 0, (2, 1): SILENT,      # mains.L <- file 1
        (0, 2): 0, (1, 2): SILENT, (2, 2): 0,      # mains.R <- file 2
        (0, 3): -6, (1, 3): -3, (2, 3): -3,        # sub <- both, summed
    }


def test_unsent_outputs_are_silenced():
    cue = AudioCue(file="a.wav", file_channels=1, outputs={"sub": 0})
    lv = levels(build_plan(show_of(cue, audio=stereo_setup())), "c1")
    assert lv[(0, 1)] == SILENT and lv[(0, 2)] == SILENT
    assert lv[(0, 3)] == 0 and lv[(1, 3)] == 0


def test_no_outputs_leaves_routing_alone():
    cue = AudioCue(file="a.wav", level=-4)
    assert levels(build_plan(show_of(cue, audio=stereo_setup())), "c1") == {(0, 0): -4}


def test_unknown_channel_count_warns_and_skips_crosspoints():
    cue = AudioCue(number="1", file="missing.wav", outputs={"mains": 0})
    plan = build_plan(show_of(cue, audio=stereo_setup()))
    assert levels(plan, "c1") == {(0, 1): 0, (0, 2): 0, (0, 3): SILENT}
    assert any("set file_channels" in w for w in plan.warnings)


def test_channel_count_read_from_file(tmp_path):
    with wave.open(str(tmp_path / "a.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\0\0" * 10)
    cue = AudioCue(file="a.wav", outputs={"mains": 0})
    plan = build_plan(show_of(cue, audio=stereo_setup()), base_dir=tmp_path)
    assert levels(plan, "c1")[(1, 2)] == 0  # mono reaches mains.R
    assert not plan.warnings


def test_devices_become_patches():
    setup = stereo_setup(devices=[
        {"id": "front", "routes": {"mains": [1, 2]}, "x-qlab": {"patch": "Main patch"}},
        {"id": "subs", "routes": {"sub": 1}},
    ])
    show = show_of(
        AudioCue(id="a", file="a.wav", file_channels=2, outputs={"mains": 0}),
        AudioCue(id="b", file="b.wav", file_channels=2, outputs={"sub": 0}),
        audio=setup,
    )
    plan = build_plan(show)
    assert [p.name for p in plan.patches] == ["Main patch", "subs"]
    assert props(plan, "c1")["patch"] == "Main patch"
    assert props(plan, "c2")["patch"] == "subs"
    assert levels(plan, "c2") == {(0, 1): 0, (1, 1): -3, (2, 1): -3}
    sheet = "\n".join(plan.setup_sheet())
    assert "cue output 1: sub -> device output 1" in sheet


def test_cue_spanning_two_patches_warns():
    setup = stereo_setup(devices=[{"id": "front", "routes": {"mains": [1, 2]}},
                                  {"id": "subs", "routes": {"sub": 1}}])
    plan = build_plan(show_of(AudioCue(number="1", file="a.wav", file_channels=1,
                                       outputs={"mains": 0, "sub": 0}), audio=setup))
    assert any("sub is not on patch 'front'" in w for w in plan.warnings)


def test_unrouted_output_warns():
    setup = stereo_setup(devices=[{"id": "front", "routes": {"mains": [1, 2]}}])
    plan = build_plan(show_of(audio=setup))
    assert plan.warnings == ["audio output sub is not routed on any device"]


# --- audio cue options and fades ---------------------------------------------


def test_audio_cue_options():
    cue = AudioCue(file="a.wav", start=1, end=3, play_count=2, rate=0.5, preserve_pitch=False)
    p = props(build_plan(show_of(cue)), "c1")
    assert p["file"] == MediaFile("a.wav")
    assert (p["start_time"], p["end_time"], p["play_count"], p["rate"]) == (1, 3, 2, 0.5)
    assert p["preserve_pitch"] == Enum("disabled")


def test_loop_wins_over_play_count():
    p = props(build_plan(show_of(AudioCue(file="a.wav", loop=True, play_count=3))), "c1")
    assert p["infinite_loop"] is True and "play_count" not in p


def test_fade_sets_only_given_levels():
    show = show_of(
        AudioCue(id="a", file="a.wav", file_channels=2, outputs={"mains": 0}),
        FadeCue(id="f", target="a", duration=3, level="-inf", stop_target_when_done=True,
                outputs={"mains": {"matrix": {"L": {2: -10}}}}),
        audio=stereo_setup(),
    )
    plan = build_plan(show)
    assert levels(plan, "c2") == {(0, 0): SILENT, (2, 1): -10}
    p = props(plan, "c2")
    assert p["duration"] == 3 and p["stop_target_when_done"] is True


def test_fade_of_group_uses_first_audio_cues_patch():
    show = show_of(
        GroupCue(id="g", cues=[AudioCue(id="a", file="a.wav", file_channels=1, outputs={"sub": 0})]),
        FadeCue(id="f", target="g", outputs={"sub": -20}),
        audio=stereo_setup(),
    )
    assert levels(build_plan(show), "c3") == {(0, 3): -20}


def test_unsupported_fade_options_warn():
    show = show_of(AudioCue(id="a", file="a.wav"),
                   FadeCue(number="2", target="a", curve="linear", rate=2, outputs={"mains": 0}),
                   audio=stereo_setup())
    warnings = build_plan(show).warnings
    assert len(warnings) == 3  # curve, rate, and no known patch for the target


# --- AppleScript -------------------------------------------------------------


def test_string_escaping():
    assert applescript.string('say "hi" \\ there') == '"say \\"hi\\" \\\\ there"'
    assert applescript.string("a\nb") == '"a" & linefeed & "b"'


def test_numbers():
    assert applescript.number(2.0) == "2"
    assert applescript.number(0.25) == "0.25"
    assert applescript.number(SILENT) == str(applescript.SILENT_DB)


def test_media_root_given_or_asked():
    show = show_of(AudioCue(file="media/a.wav"))
    asked, _ = to_applescript(show)
    assert 'property mediaRoot : ""' in asked and "choose folder" in asked
    given, _ = to_applescript(show, media_root="/Users/me/Show")
    assert 'property mediaRoot : "/Users/me/Show/"' in given


def media_files(plan):
    return [s.value.path for s in plan.steps if isinstance(s, SetProperty) and isinstance(s.value, MediaFile)]


def test_media_folder_rebases_paths():
    show = show_of(
        AudioCue(number="1", file="media/thunder.wav"),
        AudioCue(number="2", file="media/sfx/rain.wav"),
        AudioCue(number="3", source="https://example.com/wind.wav"),
    )
    plan = build_plan(show).relative_to_media_dir()
    assert media_files(plan) == ["thunder.wav", "sfx/rain.wav", "wind.wav"]
    assert plan.warnings == []


def test_media_folder_uses_show_media_dir():
    show = Show(media_dir="sound/files", cue_lists=[CueList(cues=[AudioCue(file="sound/files/a.wav")])])
    assert media_files(build_plan(show).relative_to_media_dir()) == ["a.wav"]


def test_media_folder_warns_for_files_outside_it():
    show = show_of(AudioCue(number="1", file="fx/boom.wav"), AudioCue(number="2", file="fx/boom.wav"))
    plan = build_plan(show).relative_to_media_dir()
    assert media_files(plan) == ["../fx/boom.wav", "../fx/boom.wav"]
    assert plan.warnings == [
        "cue 1: fx/boom.wav is outside media_dir 'media'; it will be looked for at ../fx/boom.wav from the media folder"
    ]
    [note] = plan.notes
    assert note.cue_id == show.cue_lists[0].cues[0].id


def test_warnings_name_cues_by_number_and_name():
    show = show_of(
        AudioCue(number="3", name="Rain", file="a.wav", color="#ff0000"),
        AudioCue(name="Thunder", file="b.wav", color="#00ff00"),
        AudioCue(id="c", file="c.wav", color="#0000ff"),
    )
    labels = [w.split(": ")[0] for w in build_plan(show).warnings if "has no color" in w]
    assert labels == ['cue 3 "Rain"', 'audio cue "Thunder"', "audio cue 'c'"]


def test_media_folder_script():
    show = show_of(AudioCue(file="media/a.wav"))
    asked, _ = to_applescript(show, relative_to="media")
    assert 'choose folder with prompt "Choose the media folder:"' in asked
    assert 'my mediaFile("a.wav")' in asked
    given, _ = to_applescript(show, media_root="/Volumes/SFX", relative_to="media")
    assert 'property mediaRoot : "/Volumes/SFX/"' in given
    assert "start from the media folder: /Volumes/SFX" in given


def test_cli_media_folder(tmp_path):
    out = tmp_path / "s.applescript"
    assert main(["export", "qlab", str(TEST_SHOW), "-o", str(out), "--media-folder", "/Volumes/SFX"]) == 0
    script = out.read_text()
    assert 'my mediaFile("tone-stereo.wav")' in script and "/Volumes/SFX/" in script
    assert main(["export", "qlab", str(TEST_SHOW), "-o", str(out), "--media-folder"]) == 0
    assert "Choose the media folder" in out.read_text()


def test_cli_media_options_exclusive(capsys):
    with pytest.raises(SystemExit):
        main(["export", "qlab", str(TEST_SHOW), "--media-root", "/a", "--media-folder", "/b"])


def test_no_media_no_media_handler():
    script, _ = to_applescript(show_of(MemoCue()))
    assert "mediaRoot" not in script


def test_every_step_kind_renders():
    script, plan = to_applescript(cute.load(TEST_SHOW), base_dir=TEST_SHOW.parent)
    assert script.count("make type") == plan.cue_count + 1  # plus the cue list
    assert 'make type "fade"' in script
    assert "setLevel c3 row 1 column 3 db -3" in script
    assert "move c3 to end of c2" in script
    assert 'tell application id "com.figure53.QLab.5"' in script


def test_cli_export(tmp_path, capsys):
    out = tmp_path / "show.applescript"
    assert main(["export", "qlab", str(TEST_SHOW), "-o", str(out)]) == 0
    assert out.read_text().startswith("-- cute QLab test")
    err = capsys.readouterr().err
    assert "cue output 3: sub -> device output 1, 2" in err
    assert "warning: cue 3.10" in err


# --- media probing -----------------------------------------------------------


def test_probe_wav():
    media = TEST_SHOW.parent / "media"
    assert probe_channels(media / "tone-mono.wav") == 1
    assert probe_channels(media / "tone-stereo.wav") == 2


def test_probe_aiff(tmp_path):
    comm = struct.pack(">hIh", 6, 0, 16) + b"\0" * 10
    body = b"AIFF" + b"COMM" + struct.pack(">I", len(comm)) + comm
    path = tmp_path / "a.aiff"
    path.write_bytes(b"FORM" + struct.pack(">I", len(body)) + body)
    assert probe_channels(path) == 6


def test_probe_missing_or_unknown(tmp_path):
    assert probe_channels(tmp_path / "nope.wav") is None
    (tmp_path / "x.txt").write_text("hello")
    assert probe_channels(tmp_path / "x.txt") is None
