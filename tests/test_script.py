"""Script cues (RUNTIME.md §4.4): the format, the exports, and the reference engine's stand-in."""

import pytest
from pydantic import ValidationError

from cute import script
from cute.export.qlab import build_plan
from cute.export.qlc import to_qlc
from cute.model import ScriptCue, ScriptLanguage, Show
from cute.model.cues import SCRIPT_MAX_LENGTH
from cute.runtime import Engine, EngineError, run_case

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


def test_show_calls_skip_comments_and_other_strings():
    cue = ScriptCue(id="s", code="\n".join([
        'show.start("a")',
        "-- show.start(\"in a comment\")",
        "--[[ show.stop('in a long comment') ]]",
        'local s = "show.go(\'in a string\')"',
        "show.standby('main', \"b\")",
        "show.standby(\"main\", nil)",
        "show.start(id)",
        "myshow.start('not show')",
        "show . stop ( 'c' )",
    ]))
    assert cue.show_calls() == [
        ("start", ("a",)), ("standby", ("main", "b")), ("standby", ("main",)), ("stop", ("c",)),
    ]


def test_ids_a_script_names_that_arent_there_are_warnings():
    s = Show.model_validate({"cute": 1, "cue_lists": [
        {"id": "main", "cues": [
            {"type": "script", "id": "s", "number": 1, "code": "\n".join([
                'show.start("a") show.start("main") show.state("g")',  # all fine
                'show.go("a")',  # a cue, not a list
                'show.start("nope")',
                'show.cues("a")',  # not a group
                'show.standby("main", "x")',  # x is on the other list
                'show.standby("main", "a")',  # fine
            ])},
            {"type": "memo", "id": "a"},
            {"type": "group", "id": "g", "cues": []},
        ]},
        {"id": "other", "cues": [{"type": "memo", "id": "x"}]},
    ]})
    warnings = [w for w in s.warning_issues() if w.cue_id == "s"]
    assert [w.field for w in warnings] == ["code"] * 4
    assert [w.message for w in warnings] == [
        "cue 1: show.go names 'a', which is no cue list",
        "cue 1: show.start names 'nope', which is no cue or cue list",
        "cue 1: show.cues names 'a', which is no group or cue list",
        "cue 1: show.standby puts 'x' on a list it isn't in",
    ]


# --- The sandbox (cute.script)---------------------------------------------------


class Host:
    """A ScriptHost that records what the script did."""

    def __init__(self, randoms=(0.5,)):
        self.calls = []
        self.randoms = list(randoms)

    def __getattr__(self, name):
        if name in ("go", "start", "stop", "pause", "resume", "standby"):
            return lambda *args: self.calls.append((name, *args))
        raise AttributeError(name)

    def state(self, id):
        return "idle"

    def cues(self, id):
        return ["a", "b"]

    def log(self, text):
        self.calls.append(("log", text))

    def random(self):
        return self.randoms.pop(0)


def logs(code, host=None):
    host = host or Host()
    script.run(code, "cue 1", host)
    return [c[1] for c in host.calls if c[0] == "log"]


needs_lupa = pytest.mark.skipif(not script.available(), reason="needs lupa (pip install 'cute[script]')")


@needs_lupa
@pytest.mark.parametrize("name", [
    "os", "io", "require", "load", "loadstring", "dofile", "loadfile", "debug", "getfenv", "setfenv",
    "collectgarbage", "module", "package", "coroutine", "newproxy", "gcinfo", "python", "_G",
])
def test_a_script_sees_none_of_the_dangerous_globals(name):
    assert logs(f"show.log(type({name}))") == ["nil"]


@needs_lupa
def test_a_script_has_no_dump_or_randomseed():
    assert logs('show.log(type(string.dump), type(("").dump), type(math.randomseed))') == ["nil\tnil\tnil"]


@needs_lupa
def test_show_functions_are_plain_lua_functions():
    # No Python object reaches the script, so it has nothing to look inside.
    assert logs("show.log(type(show.start), type(show.state), type(print))") == ["function\tfunction\tfunction"]


@needs_lupa
def test_calls_reach_the_host_with_their_arguments():
    host = Host()
    script.run('show.go("main") show.start("a") show.standby("main", nil) show.standby("main", "b")', "cue 1", host)
    assert host.calls == [("go", "main"), ("start", "a"), ("standby", "main", None), ("standby", "main", "b")]


@needs_lupa
def test_cues_and_state_come_back_as_lua_values():
    assert logs('local c = show.cues("g") show.log(#c, c[1], c[2], show.state("a"))') == ["2\ta\tb\tidle"]


@needs_lupa
def test_math_random_uses_the_players_generator():
    host = Host(randoms=[0.0, 0.999, 0.5, 0.25])
    assert logs("show.log(math.random(3), math.random(3), math.random(10, 20), math.random())", host) == [
        "1\t3\t15\t0.25"
    ]


@needs_lupa
def test_a_wrong_argument_is_an_error_naming_the_line():
    with pytest.raises(script.ScriptError, match=r"cue 1:2: show.start: expected a cue id, got number"):
        script.run("local x = 1\nshow.start(5)", "cue 1", Host())


@needs_lupa
def test_what_a_script_did_before_an_error_stands():
    host = Host()
    with pytest.raises(script.ScriptError, match="cue 1:1: boom"):
        script.run('show.start("a") error("boom") show.start("b")', "cue 1", host)
    assert host.calls == [("start", "a")]


@needs_lupa
def test_a_script_that_runs_forever_is_stopped():
    with pytest.raises(script.ScriptError, match="ran too long"):
        script.run("while true do end", "cue 1", Host())
    with pytest.raises(script.ScriptError, match="ran too long"):
        script.run("while true do pcall(function() while true do end end) end", "cue 1", Host())


@needs_lupa
def test_an_endless_tostring_on_an_error_is_stopped_too():
    code = "error(setmetatable({}, {__tostring = function() while true do end end}))"
    with pytest.raises(script.ScriptError, match="ran too long"):
        script.run(code, "cue 1", Host())


@needs_lupa
def test_a_script_that_uses_too_much_memory_is_stopped():
    code = 'local t = {} local s = string.rep("x", 1024 * 1024) for i = 1, 100 do t[i] = s .. i end'
    with pytest.raises(script.ScriptError, match="too much memory"):
        script.run(code, "cue 1", Host())


@needs_lupa
def test_nothing_carries_over_between_runs():
    script.run("x = 1 string.upper = nil", "cue 1", Host())
    assert logs("show.log(type(x), type(string.upper))") == ["nil\tfunction"]


@needs_lupa
def test_check_reports_compile_errors_and_refuses_bytecode():
    assert script.check("show.start('a')", "cue 1") is None
    assert "cue 1:1:" in script.check("show.start(", "cue 1")
    assert "source text" in script.check("\x1bLua", "cue 1")
    with pytest.raises(script.ScriptError, match="source text"):
        script.run("\x1bLuaQ", "cue 1", Host())


# --- In the reference engine -------------------------------------------------------


def case(cues, steps=({"at": 0, "go": "main"},)):
    return {"name": "t", "show": {"cute": 1, "cue_lists": [{"id": "main", "cues": cues}]}, "script": list(steps)}


@needs_lupa
def test_the_engine_reports_a_script_error_with_the_cue_and_line():
    show_ = show([{"type": "script", "id": "s", "number": 4, "code": 'show.log("a")\nshow.go("s")'}])
    engine = Engine(show_)
    engine.go("main")
    engine.run_until_idle()
    assert engine.errors == [{"at": 0, "cue": "s", "message": "cue 4:2: show.go: no cue list 's'"}]


@needs_lupa
def test_a_script_that_doesnt_compile_is_refused_before_the_show():
    with pytest.raises(EngineError, match=r"doesn't compile: cue 4:1:"):
        Engine(show([{"type": "script", "id": "s", "number": 4, "code": "show.go("}]))


@needs_lupa
def test_math_random_follows_the_engine_seed():
    cues = [{"type": "script", "id": "s", "code": "for i = 1, 5 do show.log(math.random(1000)) end"}]

    def picks(seed):
        return [e["text"] for e in run_case({**case(cues), "seed": seed}) if e["event"] == "log"]

    assert picks(1) == picks(1)
    assert picks(1) != picks(2)


@needs_lupa
def test_a_script_can_stop_its_own_cue():
    events = run_case(case([{"type": "script", "id": "s", "code": 'show.stop("s")'}]))
    assert [(e.get("cue"), e["event"]) for e in events if e["event"] != "playhead"] == [
        ("s", "start"), ("s", "action"), ("s", "stopped"),
    ]


@needs_lupa
def test_scripts_starting_themselves_forever_are_a_runaway(monkeypatch):
    monkeypatch.setattr("cute.runtime.MAX_EVENTS", 200)
    cues = [{"type": "script", "id": "s", "retrigger": "restart", "code": 'show.start("s")'}]
    with pytest.raises(EngineError, match="too many events"):
        run_case(case(cues))
