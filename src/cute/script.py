"""Running script cues (RUNTIME.md §4.4) in a sandbox, for the reference engine.

Luau has no Python binding, so this runs scripts with Lua 5.1 (through
lupa), the language Luau grew from. Scripts that keep to the part the two
share run the same here as in a player; conformance cases keep to it.

The sandbox:

- A new Lua state for every run (and every compile check), capped at
  ``MAX_MEMORY``: nothing carries over between runs or scripts.
- The script's environment is a new table holding only the allowlist of
  §4.4 and the ``show`` table. The state's own globals (``os``, ``io``,
  ``debug``, ``load``, lupa's ``python``) are never reachable from it.
- ``show`` functions are Lua closures over Python callbacks that check
  their arguments, never raise, and return only strings and numbers, so no
  Python object ever reaches the script.
- The script runs in a coroutine of its own, whose count hook ends it
  after ``MAX_INSTRUCTIONS``; from then on the hook fires at every
  instruction, so ``pcall`` can't outlast it.
- Binary chunks are refused (Lua 5.1 would load bytecode, which is unsafe).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

MAX_INSTRUCTIONS = 2_000_000
"""Lua instructions a run may take: about 10 ms (RUNTIME.md §4.4)."""
HOOK_EVERY = 1000
MAX_MEMORY = 16 * 2**20
"""Bytes a run's Lua state may hold (§4.4)."""

try:
    from lupa import lua51
except ImportError:  # pragma: no cover - lupa is optional (pip install cute[script])
    lua51 = None


class ScriptError(Exception):
    """A script didn't compile, failed, or reached a limit. The message names the cue and line."""


class ScriptHost(Protocol):
    """What a script can do to the show. Each method raises ``ScriptError`` for a bad id."""

    def go(self, list_id: str) -> None: ...
    def start(self, id: str) -> None: ...
    def stop(self, id: str) -> None: ...
    def pause(self, id: str) -> None: ...
    def resume(self, id: str) -> None: ...
    def standby(self, list_id: str, cue_id: str | None) -> None: ...
    def state(self, id: str) -> str: ...
    def cues(self, id: str) -> list[str]: ...
    def log(self, text: str) -> None: ...
    def random(self) -> float: ...


def available() -> bool:
    return lua51 is not None


def check(code: str, name: str) -> str | None:
    """The compile error in a script (naming ``name`` and the line), or None."""
    runtime = _runtime()
    if code.startswith("\x1b"):
        return f"{name}: a script must be source text"
    ok, message = runtime.eval("function(code, name) local f, e = loadstring(code, '=' .. name) return f ~= nil, e end")(
        code.encode(), name.encode()
    )
    return None if ok else _text(message)


def run(code: str, name: str, host: ScriptHost) -> None:
    """Run a script to its end. Raises ``ScriptError`` if it fails; what it did before stands."""
    runtime = _runtime()
    if code.startswith("\x1b"):
        raise ScriptError(f"{name}: a script must be source text")
    try:
        ok, message, limited = runtime.compile(_SETUP)(
            code.encode(), name.encode(), MAX_INSTRUCTIONS, HOOK_EVERY, _callbacks(host)
        )
    except Exception as e:  # lupa.LuaMemoryError, LuaError: the state itself gave out
        raise ScriptError(f"{name}: {_limit_message(e)}") from None
    if limited:
        raise ScriptError(f"{name}: the script ran too long")
    if not ok:
        text = _text(message)
        if text.endswith("not enough memory"):
            raise ScriptError(f"{name}: the script used too much memory")
        raise ScriptError(text)


def _runtime() -> Any:
    if lua51 is None:
        raise ScriptError("running script cues needs lupa (pip install 'cute[script]')")
    runtime = lua51.LuaRuntime(
        register_eval=False,
        register_builtins=False,
        unpack_returned_tuples=True,
        encoding=None,  # strings cross as bytes; decoded here, never by lupa
        max_memory=MAX_MEMORY,
        attribute_filter=_no_attributes,
    )
    runtime.execute("python = nil; string.dump = nil")
    return runtime


def _no_attributes(obj: Any, name: Any, is_setting: bool) -> Any:
    raise AttributeError("scripts can't reach into the player")


def _text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _limit_message(error: Exception) -> str:
    if type(error).__name__ == "LuaMemoryError":
        return "the script used too much memory"
    return f"the script failed: {error}"


def _callbacks(host: ScriptHost) -> Callable[..., Any]:
    """One Python function the Lua side calls as ``py(name, ...)``. It returns
    ``true, values...`` or ``false, message``, and never raises."""

    def ident(value: Any, what: str) -> str:
        if not isinstance(value, bytes):
            raise ScriptError(f"expected {what}, got {_lua_type(value)}")
        return value.decode("utf-8", "replace")

    def call(name: Any, *args: Any) -> tuple[Any, ...]:
        try:
            fn = name.decode()
            if fn == "go":
                host.go(ident(args[0] if args else None, "a cue list id"))
            elif fn in ("start", "stop", "pause", "resume"):
                getattr(host, fn)(ident(args[0] if args else None, "a cue id"))
            elif fn == "standby":
                list_id = ident(args[0] if args else None, "a cue list id")
                cue = args[1] if len(args) > 1 else None
                host.standby(list_id, None if cue is None else ident(cue, "a cue id or nil"))
            elif fn == "state":
                return (True, host.state(ident(args[0] if args else None, "a cue id")).encode())
            elif fn == "cues":
                return (True, *(c.encode() for c in host.cues(ident(args[0] if args else None, "a group or cue list id"))))
            elif fn == "log":
                host.log(_text(args[0]))
            elif fn == "random":
                return (True, host.random())
            else:
                raise ScriptError(f"no show.{fn}")
            return (True,)
        except ScriptError as e:
            return (False, f"show.{_text(name)}: {e}".encode())
        except Exception as e:  # a bug in the host: still never a Python object in Lua
            return (False, f"show.{_text(name)}: {type(e).__name__}: {e}".encode())

    return call


def _lua_type(value: Any) -> str:
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    return "a table or function"


# Runs with the state's full library (only this code sees it), builds the
# script's environment, and runs the script under the count hook.
_SETUP = r"""
local code, name, max_instructions, every, py = ...
local sethook, loadstring, setfenv, pcall, error = debug.sethook, loadstring, setfenv, pcall, error
local select, tostring, floor, concat = select, tostring, math.floor, table.concat

local function copy(t)
  local c = {}
  for k, v in pairs(t) do c[k] = v end
  return c
end

local function call(fn, ...)
  local r = {py(fn, ...)}
  if not r[1] then error(r[2], 3) end
  return r
end
local function action(fn) return function(...) call(fn, ...) end end

local show = {
  go = action("go"), start = action("start"), stop = action("stop"),
  pause = action("pause"), resume = action("resume"), standby = action("standby"),
  state = function(id) return call("state", id)[2] end,
  cues = function(id)
    local r = call("cues", id)
    local t = {}
    for i = 2, #r do t[i - 1] = r[i] end
    return t
  end,
}
local function log(...)
  local parts = {}
  for i = 1, select("#", ...) do parts[i] = tostring((select(i, ...))) end
  call("log", concat(parts, "\t"))
end
show.log = log

local m = copy(math)
m.randomseed = nil
function m.random(lo, hi)
  local r = call("random")[2]
  if lo == nil then return r end
  if hi == nil then lo, hi = 1, lo end
  lo, hi = floor(lo), floor(hi)
  if lo > hi then error("bad argument to 'random' (interval is empty)", 2) end
  return lo + floor(r * (hi - lo + 1))
end

local env = {
  assert = assert, error = error, ipairs = ipairs, next = next, pairs = pairs,
  pcall = pcall, xpcall = xpcall, select = select, tonumber = tonumber,
  tostring = tostring, type = type, unpack = unpack, rawequal = rawequal,
  rawget = rawget, rawset = rawset, getmetatable = getmetatable,
  setmetatable = setmetatable, print = log, show = show,
  rawlen = function(v) return #v end,
  string = copy(string), table = copy(table), math = m,
}

local f, message = loadstring(code, "=" .. name)
if not f then return false, message, false end
setfenv(f, env)

-- The script runs in its own coroutine, the only thread with the hook.
-- Once over the limit the hook fires at every instruction, so no Lua code
-- can run after a pcall catches it: the error unwinds to the top.
local co = coroutine.create(function()
  local ok, err = pcall(f)
  if ok then return true end
  -- Still under the hook: an error value's __tostring could run forever.
  local shown, text = pcall(tostring, err)
  return false, shown and text or "the script failed"
end)
local count, limited = 0, false
local function hook()
  count = count + every
  if count >= max_instructions then
    if not limited then
      limited = true
      sethook(co, hook, "", 1)
    end
    error("the script ran too long", 0)
  end
end
sethook(co, hook, "", every)
local resumed, ok, message = coroutine.resume(co)
if not resumed then ok, message = false, tostring(ok) end
return ok, message, limited
"""
