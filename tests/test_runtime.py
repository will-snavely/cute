"""The reference engine against the conformance cases (RUNTIME.md §10), and its edges."""

import math
from pathlib import Path

import pytest
import yaml

from cute.model import Show
from cute.runtime import Engine, EngineError, MediaInfo, iter_case_files, run_case

CASES = Path(__file__).parent.parent / "conformance"


def _close(expected, actual) -> bool:
    if expected == "-inf":
        expected = -math.inf
    if isinstance(expected, dict):
        return isinstance(actual, dict) and set(map(str, expected)) == set(map(str, actual)) and all(
            _close(v, {str(k): w for k, w in actual.items()}[str(k)]) for k, v in expected.items()
        )
    if isinstance(expected, (int, float)) and not isinstance(expected, bool) and isinstance(actual, (int, float)):
        if math.isinf(expected) or math.isinf(actual):
            return expected == actual
        return abs(expected - actual) < 1e-6
    return expected == actual


def _matches(expected: dict, actual: dict) -> bool:
    """Same event; for "values" and "look" events only the values the case gives are compared."""
    if expected.get("event") in ("values", "look"):
        return all(k in actual and _close(v, actual[k]) for k, v in expected.items())
    return set(expected) == set(actual) and all(_close(v, actual[k]) for k, v in expected.items())


def test_there_are_cases():
    assert len(list(iter_case_files(str(CASES)))) >= 15


@pytest.mark.parametrize("path", list(iter_case_files(str(CASES))), ids=lambda p: Path(p).stem)
def test_conformance(path):
    case = yaml.safe_load(Path(path).read_text())
    actual = run_case(case)
    expected = case["expect"]
    shown = "\n".join(map(str, actual))
    assert len(actual) == len(expected), f"{case['name']}: got\n{shown}"
    for i, (e, a) in enumerate(zip(expected, actual)):
        assert _matches(e, a), f"{case['name']}: event {i}: expected {e}, got {a}\nall:\n{shown}"


def _show(cues, **extra):
    return Show.model_validate({"cute": 1, **extra, "cue_lists": [{"id": "main", "cues": cues}]})


def test_random_group_plays_each_cue_before_repeating():
    show = _show([{"type": "group", "id": "g", "mode": "start_random", "cues": [
        {"type": "memo", "id": f"m{i}"} for i in range(4)
    ]}])
    engine = Engine(show, seed=3)
    picks = []
    for t in range(8):
        engine.advance(float(t))
        before = len(engine.events)
        engine.start("g")
        engine.advance(float(t))
        picks += [e["cue"] for e in engine.events[before:] if e["event"] == "start" and e["cue"] != "g"]
    assert sorted(picks[:4]) == ["m0", "m1", "m2", "m3"]
    assert sorted(picks[4:]) == ["m0", "m1", "m2", "m3"]


def test_unknown_sound_length_is_an_error():
    show = _show([{"type": "audio", "id": "a", "file": "a.wav"}])
    with pytest.raises(EngineError, match="no length known for 'a.wav'"):
        Engine(show)
    Engine(show, media={"a.wav": MediaInfo(3)})
    Engine(show, media=lambda path: MediaInfo(3))


def test_cues_starting_each_other_with_no_delay_are_caught():
    show = _show([
        {"type": "memo", "id": "a", "triggers": [{"type": "cue", "cue": "b", "event": "end"}]},
        {"type": "memo", "id": "b", "triggers": [{"type": "cue", "cue": "a", "event": "end"}]},
    ])
    engine = Engine(show)
    engine.start("a")
    with pytest.raises(EngineError, match="too many events"):
        engine.run_until_idle()


def test_a_long_show_is_not_a_runaway(monkeypatch):
    # The guard counts one advance's events: a show that runs for hours, one
    # cue at a time, never trips it however many events it makes in all.
    monkeypatch.setattr("cute.runtime.MAX_EVENTS", 20)
    engine = Engine(_show([{"type": "memo", "id": "m"}]))
    for t in range(100):
        engine.advance(float(t))
        engine.start("m")
        engine.advance(float(t))
    assert len(engine.events) > 200


def test_second_stop_all_stops_at_once():
    show = _show([{"type": "wait", "id": "a", "duration": 10}])
    engine = Engine(show)
    engine.start("a")
    engine.advance(1)
    engine.stop_all()
    engine.advance(1.5)
    engine.stop_all()
    assert engine.events[-1] == {"at": 1.5, "cue": "a", "event": "stopped"}
    assert engine.active() == []


def test_stopping_a_fade_leaves_the_level_where_it_got_to():
    show = _show([
        {"type": "audio", "id": "a", "file": "a.wav", "loop": True},
        {"type": "fade", "id": "f", "target": "a", "level": -40, "duration": 4, "curve": "linear"},
    ])
    engine = Engine(show, media={"a.wav": MediaInfo(5)})
    engine.start("a")
    engine.start("f")
    engine.advance(1)
    engine.stop("f")
    engine.advance(3)
    assert engine.values("a")["level"] == pytest.approx(-10)


def test_a_group_fade_moves_pictures_and_sounds():
    show = _show([
        {"type": "group", "id": "g", "mode": "timeline", "cues": [
            {"type": "image", "id": "i", "file": "a.png"},
            {"type": "audio", "id": "a", "file": "a.wav"},
        ]},
        {"type": "fade", "id": "f", "target": "g", "duration": 1, "opacity": 0, "level": -20,
         "stop_target_when_done": True},
    ])
    engine = Engine(show, media={"a.wav": MediaInfo(10)})
    engine.start("g")
    engine.advance(1)
    engine.start("f")
    engine.advance(1.5)
    assert engine.look("i")["opacity"] == pytest.approx(50)
    assert engine.values("a")["level"] == pytest.approx(-10)
    assert engine.look("a") is None and engine.values("i") is None
    engine.advance(2)
    assert engine.active() == []


def test_pausing_a_rate_fade_holds_the_rate_it_had():
    show = _show([
        {"type": "audio", "id": "p", "file": "b.wav"},
        {"type": "fade", "id": "r", "target": "p", "rate": 2, "duration": 2, "curve": "linear"},
    ])
    engine = Engine(show, media={"b.wav": MediaInfo(10)})
    engine.start("p")
    engine.advance(4)
    engine.start("r")
    engine.advance(5)
    engine.pause("r")  # rate 1.5, 5.25 s played
    engine.advance(6)
    assert engine.values("p")["position"] == pytest.approx(6.75)
    engine.resume("r")  # 1 s more of fade: +1.75 s, then 1.5 s left at rate 2
    engine.run_until_idle()
    ends = {e["cue"]: e["at"] for e in engine.events if e["event"] == "end"}
    assert ends == {"r": pytest.approx(7), "p": pytest.approx(7.75)}


def test_stopping_a_cue_list_stops_its_cues_and_continues():
    show = _show([
        {"type": "wait", "id": "a", "duration": 1, "continue": "auto_follow", "post_wait": 5},
        {"type": "memo", "id": "b"},
        {"type": "wait", "id": "c", "duration": 9},
    ])
    engine = Engine(show)
    engine.start("a")
    engine.start("c")
    engine.advance(2)
    engine.stop("main")
    engine.run_until_idle()
    assert [e for e in engine.events if e["cue"] == "b"] == []
    assert engine.events[-1] == {"at": 2, "cue": "c", "event": "stopped"}
