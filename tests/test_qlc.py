"""The QLC+ exporter. The XML shapes here were checked by loading exports in QLC+ 4.14."""

import io
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from cute.cli import main
from cute.export.qlc import INFINITE, channel_name, fixture_definition, to_qlc
from cute.io import load
from cute.model import Show

NS = {"q": "http://www.qlcplus.org/Workspace"}
FNS = {"f": "http://www.qlcplus.org/FixtureDefinition"}
EXAMPLE = Path(__file__).parent.parent / "examples" / "lighting.yaml"

RIG = {
    "fixture_types": [{"id": "fx", "channels": ["intensity", "pan", "pan_fine", "gobo_rotation"]}],
    "fixtures": [
        {"id": "d1", "address": 1},
        {"id": "led", "type": "rgb", "address": "1/10"},
        {"id": "m1", "type": "fx", "address": "2/1"},
        {"id": "loose"},
    ],
}


def show(cues, rig=RIG, lists=None):
    data = {"cute": 1, "title": "Test", "rig": rig, "cue_lists": lists or [{"id": "main", "name": "Main", "cues": cues}]}
    return Show.model_validate(data)


def parse(export):
    return ET.fromstring(export.workspace.text.split("\n", 2)[2])


def functions(root, kind):
    return root.findall(f"q:Engine/q:Function[@Type='{kind}']", NS)


def fixture_values(scene):
    out = {}
    for fv in scene.findall("q:FixtureVal", NS):
        nums = [int(n) for n in fv.text.split(",")]
        out[int(fv.get("ID"))] = nums[1::2]
    return out


def test_example_matches_the_hand_checked_dmx():
    export = to_qlc(load(EXAMPLE), "lighting")
    assert export.workspace.name == "lighting.qxw"
    assert sorted(f.name for f in export.definitions) == ["cute-drgb.qxf", "cute-spot.qxf"]
    root = parse(export)
    scenes = functions(root, "Scene")
    assert [s.get("Name") for s in scenes] == ["1 Preset", "2 Scene 1", "3 Sunset", "4 Blackout"]
    first = fixture_values(scenes[0])
    assert first[0] == [77]  # front at 30%
    assert first[3] == [102, 32, 48, 128]  # cyc: intensity 40, #203080
    assert first[5] == [0, 128, 0, 128, 0, 0, 0, 0, 0]  # spot at home: pan/tilt centred (16-bit)
    sunset = fixture_values(scenes[2])
    assert sunset[1] == [230]  # fos-2 tracks from cue 2
    assert sunset[3] == [102, 255, 106, 26]


def test_patch_and_definitions():
    export = to_qlc(show([{"type": "light", "levels": {"d1": 50}}]))
    root = parse(export)
    fixtures = root.findall("q:Engine/q:Fixture", NS)
    rows = [
        (f.findtext("q:Manufacturer", namespaces=NS), f.findtext("q:Model", namespaces=NS),
         f.findtext("q:Mode", namespaces=NS), f.findtext("q:Universe", namespaces=NS),
         f.findtext("q:Address", namespaces=NS), f.findtext("q:Channels", namespaces=NS))
        for f in fixtures
    ]
    assert rows == [
        ("Generic", "Generic", "Generic", "0", "0", "1"),
        ("cute", "rgb", "3 channel", "0", "9", "3"),
        ("cute", "fx", "4 channel", "1", "0", "4"),
    ]
    assert "fixture 'loose' isn't patched" in " ".join(export.warnings)
    assert len(root.findall("q:Engine/q:InputOutputMap/q:Universe", NS)) == 4

    fx = next(f for f in export.definitions if f.name == "cute-fx.qxf")
    assert fx.text.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE FixtureDefinition>\n')
    definition = ET.fromstring(fx.text.split("\n", 2)[2])
    channels = definition.findall("f:Channel", FNS)
    assert [(c.get("Name"), c.get("Preset")) for c in channels] == [
        ("Intensity", "IntensityMasterDimmer"), ("Pan", "PositionPan"), ("Pan fine", "PositionPanFine"),
        ("Gobo rotation", None),
    ]
    assert channels[3].findtext("f:Group", namespaces=FNS) == "Gobo"
    assert definition.findtext("f:Type", namespaces=FNS) == "Moving Head"
    mode = definition.find("f:Mode", FNS)
    assert mode.get("Name") == "4 channel"
    assert [c.text for c in mode] == ["Intensity", "Pan", "Pan fine", "Gobo rotation"]


def test_channel_names():
    assert channel_name("pan_fine") == "Pan fine"
    assert channel_name("uv") == "UV"
    assert fixture_definition("rgb", ("red", "green", "blue")).name == "cute-rgb.qxf"


def test_chaser_steps_and_timing():
    cues = [
        {"type": "light", "number": 1, "levels": {"d1": 50}, "duration": 2},
        {"type": "light", "number": 2, "levels": {"d1": 80}, "up": 1, "down": 4,
         "continue": "auto_continue", "post_wait": 5},
        {"type": "light", "number": 3, "levels": {"d1": 0}, "duration": 3, "continue": "auto_follow", "post_wait": 1},
        {"type": "light", "number": 4, "levels": {"d1": 10}, "duration": 6, "continue": "auto_continue", "post_wait": 2},
    ]
    export = to_qlc(show(cues))
    root = parse(export)
    chaser = functions(root, "Chaser")[0]
    assert chaser.get("Name") == "Main"
    assert chaser.find("q:SpeedModes", NS).attrib == {"FadeIn": "PerStep", "FadeOut": "PerStep", "Duration": "PerStep"}
    steps = [s.attrib for s in chaser.findall("q:Step", NS)]
    # GO: holds forever. Fade out is how the next cue fades levels down.
    assert steps[0] == {"Number": "0", "FadeIn": "2000", "Hold": str(INFINITE), "FadeOut": "4000",
                        "Duration": str(INFINITE), "Note": "cue 1"}
    assert (steps[1]["FadeIn"], steps[1]["Hold"], steps[1]["Duration"]) == ("1000", "4000", "5000")
    # Auto-follow: after the slower fade (3s) plus the post wait.
    assert (steps[2]["Hold"], steps[2]["Duration"]) == ("1000", "4000")
    # Auto-continue sooner than the fade in: as soon as QLC+ can.
    assert steps[3]["Hold"] == "0"
    assert any("can't start the next step before" in w for w in export.warnings)
    scene_ids = [s.get("ID") for s in functions(root, "Scene")]
    assert [s.text for s in chaser.findall("q:Step", NS)] == scene_ids


def test_virtual_console_has_a_cue_list_per_list_and_buttons_for_media():
    lists = [
        {"id": "a", "name": "Lights", "cues": [
            {"type": "light", "levels": {"d1": 50}},
            {"type": "audio", "number": 2, "name": "Rain", "file": "media/rain.wav", "level": -6, "loop": True},
            {"type": "group", "mode": "timeline", "cues": [
                {"type": "video", "name": "Clip", "file": "media/clip.mp4"},
                {"type": "light", "levels": {"d1": 0}},
            ]},
        ]},
        {"id": "b", "cues": [{"type": "memo", "name": "Note"}]},
    ]
    export = to_qlc(show(None, lists=lists), media_prefix="../show")
    root = parse(export)
    assert root.get("CurrentWindow") == "VirtualConsole"
    frame = root.find("q:VirtualConsole/q:Frame", NS)
    cue_lists = frame.findall("q:CueList", NS)
    assert [c.get("Caption") for c in cue_lists] == ["Lights"]  # list b has no light cues
    assert cue_lists[0].findtext("q:Chaser", namespaces=NS) == functions(root, "Chaser")[0].get("ID")
    buttons = frame.findall("q:Button", NS)
    assert [b.get("Caption") for b in buttons] == ["2 Rain", "Clip"]
    ids = [w.get("ID") for w in frame]
    assert len(set(ids)) == len(ids)

    audio = functions(root, "Audio")[0]
    assert audio.get("Name") == "2 Rain"
    assert audio.findtext("q:RunOrder", namespaces=NS) == "Loop"
    source = audio.find("q:Source", NS)
    assert source.text == "../show/media/rain.wav"
    assert source.get("Volume") == "0.5012"
    video = functions(root, "Video")[0]
    assert video.find("q:Source", NS).text == "../show/media/clip.mp4"
    assert buttons[0].find("q:Function", NS).get("ID") == audio.get("ID")
    assert export.cue_count == 4
    assert any("timeline group" in w for w in export.warnings)
    assert any("Virtual Console" in line for line in export.setup_sheet)


def test_raw_dmx_on_unpatched_addresses_gets_a_stand_in():
    cues = [
        {"type": "light", "levels": {"d1": 100}, "dmx": {"1/1": 10, "1/300": 255}},
        {"type": "light", "levels": {"d1": 50}},
    ]
    root = parse(to_qlc(show(cues)))
    fixtures = root.findall("q:Engine/q:Fixture", NS)
    assert fixtures[-1].findtext("q:Name", namespaces=NS) == "DMX 1/300"
    assert fixtures[-1].findtext("q:Address", namespaces=NS) == "299"
    scenes = functions(root, "Scene")
    first, second = fixture_values(scenes[0]), fixture_values(scenes[1])
    assert first[0] == [10]  # raw value wins over the level
    assert first[3] == [255]
    assert second[0] == [10] and second[3] == [255]  # raw values track


def test_cues_with_no_counterpart_are_noted():
    cues = [
        {"type": "light", "id": "l1", "levels": {"d1": 50}, "pre_wait": 1, "armed": False},
        {"type": "stop", "target": "l1"},
    ]
    warnings = " | ".join(to_qlc(show(cues)).warnings)
    assert "stop cues aren't exported to QLC+" in warnings
    assert "no pre wait" in warnings
    assert "can't be disarmed" in warnings


def test_zip_holds_every_file():
    export = to_qlc(load(EXAMPLE), "lighting")
    names = zipfile.ZipFile(io.BytesIO(export.zip())).namelist()
    assert names == ["lighting.qxw", "cute-drgb.qxf", "cute-spot.qxf"]


def test_cli_writes_the_workspace_and_definitions(tmp_path, capsys):
    show_dir = tmp_path / "show"
    show_dir.mkdir()
    (show_dir / "s.yaml").write_text(
        "cute: 1\nrig: {fixtures: [{id: a, type: rgb, address: 1}]}\n"
        "cue_lists: [{id: m, cues: [{type: light, levels: {a: 100}}, {type: audio, file: media/x.wav}]}]\n"
    )
    out = tmp_path / "out" / "mine.qxw"
    assert main(["export", "qlc", str(show_dir / "s.yaml"), "-o", str(out)]) == 0
    assert out.is_file() and (out.parent / "cute-rgb.qxf").is_file()
    assert "<Source>../show/media/x.wav</Source>" in out.read_text()

    assert main(["export", "qlc", str(show_dir / "s.yaml")]) == 0
    assert "<Source>media/x.wav</Source>" in (show_dir / "s.qxw").read_text()
    assert "Inputs/Outputs" in capsys.readouterr().err

    assert main(["export", "qlc", str(show_dir / "s.yaml"), "--media-root", "/x"]) == 2


@pytest.mark.parametrize("level, volume", [(0, None), (-20, "0.1")])
def test_audio_volume(level, volume):
    export = to_qlc(show([{"type": "audio", "file": "a.wav", "level": level}]))
    source = functions(parse(export), "Audio")[0].find("q:Source", NS)
    assert source.get("Volume") == volume
