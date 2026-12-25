"""The reference engine: runs a show as RUNTIME.md describes, on a simulated clock.

It plays no sound. It says what happens and when (``Engine.events``) and
what each sound's levels are at any moment (``Engine.values``), so the
conformance cases in ``conformance/`` can be checked against RUNTIME.md, and
players can be checked against the cases.

    engine = Engine(show, media={"media/rain.wav": MediaInfo(length=30, channels=2)})
    engine.go("main")
    engine.advance(5.0)
    engine.events   # [{"at": 0.0, "cue": "rain", "event": "start"}, ...]

Times are seconds on the show clock, which starts at 0 when the engine is made.
"""

from __future__ import annotations

import heapq
import itertools
import math
import random
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

from cute import script
from cute.model import Show
from cute.model.audio import PlaybackCue, default_matrix
from cute.model.base import ContinueMode
from cute.model.cues import (
    Cue,
    FadeCue,
    FadeCurve,
    FadeMode,
    GroupCue,
    GroupMode,
    MemoCue,
    PauseCue,
    ScriptCue,
    StartCue,
    StopCue,
    WaitCue,
)
from cute.model.lighting import LightCue
from cute.model.show import CueList
from cute.model.triggers import CueEvent, CueTrigger, HotkeyTrigger, Retrigger, normalize_key
from cute.model.video import ImageCue, VideoCue, VisualCue

INF = math.inf
FLOOR_DB = -120.0
"""Where -inf sits while a level is moving (RUNTIME.md §4.2)."""
PANIC_TIME = 1.0
"""Stop all's fade, by default (§6)."""
RETRIGGER_FADE = 1.0
"""retrigger: fade_and_stop's fade (§3.2)."""
MAX_EVENTS = 100_000
"""Stop runaway shows (cues that start each other with no delay)."""


class EngineError(Exception):
    """The show can't be run as given (e.g. a sound's length is unknown)."""


@dataclass(frozen=True)
class MediaInfo:
    """What the engine needs to know about a media file."""

    length: float
    """Seconds."""
    channels: int = 2


# --- Curves ------------------------------------------------------------------


def shape(curve: FadeCurve, p: float) -> float:
    p = min(max(p, 0.0), 1.0)
    return p if curve is FadeCurve.LINEAR else p * p * (3 - 2 * p)


def shape_integral(curve: FadeCurve, p: float) -> float:
    """The integral of shape from 0 to p."""
    p = min(max(p, 0.0), 1.0)
    return p * p / 2 if curve is FadeCurve.LINEAR else p**3 - p**4 / 2


def _db(value: float) -> float:
    return FLOOR_DB if value == -INF else value


PICTURE_KEYS = ("opacity", "position.x", "position.y", "scale.x", "scale.y", "rotation")
"""The values a picture fade moves (§4.2)."""


def _is_level(key: str) -> bool:
    """Whether a value is a level in dB (faded in dB, -inf at the floor)."""
    return key in ("level", "panic", "retrigger") or key.startswith("outputs.")


# --- Clocks and timers -------------------------------------------------------


class Clock:
    """A cue's own time: runs with the show clock, except while paused."""

    def __init__(self, now: float) -> None:
        self.offset = now
        self.paused_at: float | None = None
        self.generation = 0
        self.timers: list[Timer] = []

    @property
    def paused(self) -> bool:
        return self.paused_at is not None

    def local(self, now: float) -> float:
        return (self.paused_at if self.paused_at is not None else now) - self.offset

    def to_show(self, local: float) -> float:
        return self.offset + local


@dataclass(eq=False)
class Timer:
    due: float
    """Local time on ``clock``, or show time with no clock."""
    action: Callable[[], None]
    clock: Clock | None = None
    cancelled: bool = False

    def cancel(self) -> None:
        self.cancelled = True


# --- Values (levels and rate) ------------------------------------------------


@dataclass(eq=False)
class Ramp:
    """A value moving from ``start`` to ``end``; ``progress()`` gives how far (0-1)."""

    start: float
    end: float
    curve: FadeCurve
    progress: Callable[[float], float]
    db: bool = True
    fade: Run | None = None
    """The fade cue moving it, if any."""

    def value(self, now: float) -> float:
        p = self.progress(now)
        if p >= 1:
            return self.end
        if not self.db:
            return self.start + (self.end - self.start) * shape(self.curve, p)
        a, b = _db(self.start), _db(self.end)
        return a + (b - a) * shape(self.curve, p)


@dataclass(eq=False)
class Param:
    value: float
    ramp: Ramp | None = None

    def at(self, now: float) -> float:
        return self.ramp.value(now) if self.ramp else self.value

    def settle(self, now: float) -> None:
        """Stop moving, keeping the value it has now."""
        self.value = self.at(now)
        self.ramp = None


# --- Runs and pending starts -------------------------------------------------


@dataclass(eq=False)
class Run:
    """One run of a cue, from its start until it ends or is stopped."""

    cue: Cue
    list_id: str
    scope: Run | None
    """The group run that started it (directly or through continues), if any."""
    clock: Clock
    acting: bool = False
    """Its pre-wait is over and its action has begun."""
    stopping: bool = False
    timers: list[Timer] = field(default_factory=list)
    pending: list[Pending] = field(default_factory=list)
    """Continues it set up while active, cancelled if it's stopped."""
    # Sound
    params: dict[str, Param] = field(default_factory=dict)
    sound: Sound | None = None
    faded: list[tuple[Run, str]] = field(default_factory=list)
    """For a fade cue: the (run, param) it's moving."""
    end_timer: Timer | None = None

    @property
    def id(self) -> str:
        return self.cue.id


@dataclass(eq=False)
class Sound:
    """Where a playing sound is in its file, as its rate changes."""

    pass_length: float
    """File seconds in one pass."""
    needed: float
    """File seconds to play in all: passes x pass_length, or INF to loop."""
    channels: int
    position: float = 0.0
    since: float = 0.0
    """Show time ``position`` was taken at."""


@dataclass(eq=False)
class Pending:
    """A cue due to start: a continue, the next in a playlist, or a cue trigger."""

    cue_id: str
    kind: str
    """"continue", "playlist" or "trigger"."""
    scope: Run | None
    list_id: str
    clock: Clock
    timer: Timer | None = None


# --- The engine --------------------------------------------------------------


class Engine:
    """Runs a show on a simulated clock. See the module docs."""

    def __init__(
        self,
        show: Show,
        media: Mapping[str, MediaInfo | Mapping[str, Any]] | Callable[[str], MediaInfo | None] | None = None,
        *,
        seed: int = 0,
        panic_time: float = PANIC_TIME,
    ) -> None:
        self.show = show
        self.now = 0.0
        self.events: list[dict[str, Any]] = []
        self.errors: list[dict[str, Any]] = []
        """Script errors (§4.4): ``{"at", "cue", "message"}``, each also an ``error`` event."""
        self.panic_time = panic_time
        self._media = media
        self._random = random.Random(seed)
        self._heap: list[tuple[float, int, Timer, int]] = []
        self._seq = itertools.count()
        self._runs: dict[str, Run] = {}
        self._pending: list[Pending] = []
        self._panic: Timer | None = None
        self._bags: dict[str, list[str]] = {}

        # Where every cue is.
        self._cues: dict[str, Cue] = {}
        self._list_of: dict[str, str] = {}
        self._parent: dict[str, GroupCue | None] = {}
        self._sequence: dict[str, list[Cue]] = {}
        self._lists: dict[str, CueList] = {cl.id: cl for cl in show.cue_lists}
        for cue_list in show.cue_lists:
            self._index(cue_list.cues, cue_list.id, None)
        self.playheads: dict[str, str | None] = {
            cl.id: (cl.cues[0].id if cl.cues else None) for cl in show.cue_lists
        }

        # Triggers.
        self._cue_triggers: dict[tuple[str, CueEvent], list[tuple[str, float]]] = {}
        self._hotkeys: dict[str, list[str]] = {}
        for cue in show.walk():
            for trigger in cue.triggers:
                if isinstance(trigger, CueTrigger):
                    self._cue_triggers.setdefault((trigger.cue, trigger.event), []).append((cue.id, trigger.offset))
                elif isinstance(trigger, HotkeyTrigger):
                    self._hotkeys.setdefault(trigger.key, []).append(cue.id)

        # Every sound's length is needed up front, and every script must compile (preflight, §8).
        for cue in show.walk():
            if isinstance(cue, PlaybackCue):
                self._media_info(cue)
            elif isinstance(cue, ScriptCue):
                try:
                    problem = script.check(cue.code, cue.label())
                except script.ScriptError as e:
                    raise EngineError(str(e)) from None
                if problem:
                    raise EngineError(f"the script doesn't compile: {problem}")

    def _index(self, cues: list[Cue], list_id: str, parent: GroupCue | None) -> None:
        for cue in cues:
            self._cues[cue.id] = cue
            self._list_of[cue.id] = list_id
            self._parent[cue.id] = parent
            self._sequence[cue.id] = cues
            if isinstance(cue, GroupCue):
                self._index(cue.cues, list_id, cue)

    def _media_info(self, cue: PlaybackCue) -> MediaInfo:
        path = self.show.media_path(cue)
        info: Any = None
        if callable(self._media):
            info = self._media(path)
        elif self._media is not None:
            info = self._media.get(path)
        if isinstance(info, Mapping):
            info = MediaInfo(float(info["length"]), int(info.get("channels", cue.file_channels or 2)))
        if info is None:
            raise EngineError(f"{cue.label()}: no length known for {path!r}")
        return info

    # --- operator controls

    def go(self, list_id: str) -> None:
        """GO on a cue list: start the cue at its playhead and move the playhead (§2)."""
        if list_id not in self._lists:
            raise EngineError(f"no cue list {list_id!r}")
        cue_id = self.playheads.get(list_id)
        if cue_id is None:
            return
        self.start(cue_id)
        self._set_playhead(list_id, self._after_go(self._cues[cue_id]))

    def set_playhead(self, list_id: str, cue_id: str | None) -> None:
        if cue_id is not None and self._list_of.get(cue_id) != list_id:
            raise EngineError(f"cue {cue_id!r} isn't in list {list_id!r}")
        self._set_playhead(list_id, cue_id)

    def start(self, id: str, scope: Run | None = None) -> None:
        """Start a cue (§3), or GO on a cue list."""
        if id in self._lists:
            self.go(id)
            return
        cue = self._cue(id)
        run = self._runs.get(id)
        if run is not None:
            self._retrigger(run, scope)
            return
        run = Run(cue, self._list_of[id], scope, Clock(self.now))
        self._runs[id] = run
        self._emit("start", cue=id)
        run.timers.append(self._at(run.clock, cue.pre_wait, lambda: self._action(run)))
        if cue.continue_mode is ContinueMode.AUTO_CONTINUE and self._continues(cue):
            self._continue(run, run.clock, cue.pre_wait + cue.post_wait, owned=True)
        self._fire_cue_triggers(id, CueEvent.START)

    def stop(self, id: str) -> None:
        """Stop a cue, group or cue list (§6)."""
        if id in self._lists:
            for p in [p for p in self._pending if p.list_id == id and p.kind != "trigger"]:
                self._drop(p)
            for run in self._top_runs(lambda r: r.list_id == id):
                self._stop(run)
            return
        run = self._runs.get(self._cue(id).id)
        if run is not None:
            self._stop(run)

    def pause(self, id: str) -> None:
        """Pause a cue, group or cue list (§6)."""
        self._pause_or_resume(id, pause=True)

    def resume(self, id: str) -> None:
        self._pause_or_resume(id, pause=False)

    def stop_all(self) -> None:
        """Fade every sound out over ``panic_time``, then stop everything; twice: stop now (§6)."""
        for p in list(self._pending):
            self._drop(p)
        if self._panic is not None or self.panic_time <= 0:
            if self._panic is not None:
                self._panic.cancel()
            self._stop_everything()
            return
        start = self.now
        for run in self._runs.values():
            if run.params:
                self._ramp(run, "panic", -INF, FadeCurve.LINEAR, lambda now: (now - start) / self.panic_time)
        self._panic = self._at(None, self.now + self.panic_time, self._stop_everything)

    def key(self, key: str) -> None:
        """A key press, for hotkey triggers (§7)."""
        for cue_id in self._hotkeys.get(normalize_key(key), []):
            self.start(cue_id)

    def advance(self, until: float) -> None:
        """Run everything due up to ``until`` (show time), then set the clock there."""
        first = len(self.events)  # the runaway guard counts this call's events, not the show's
        while self._heap and self._heap[0][0] <= until + 1e-12:
            time, _, timer, generation = heapq.heappop(self._heap)
            if timer.cancelled or (timer.clock is not None and generation != timer.clock.generation):
                continue
            self.now = max(self.now, time)
            timer.cancelled = True
            timer.action()
            if len(self.events) - first > MAX_EVENTS:
                raise EngineError("too many events: do cues start each other with no delay?")
        self.now = max(self.now, until)

    def run_until_idle(self, limit: float = 24 * 3600) -> None:
        """Advance until nothing more is due (or ``limit``)."""
        while self._heap:
            live = [t for t, _, timer, g in self._heap if not timer.cancelled and (timer.clock is None or g == timer.clock.generation)]
            if not live or min(live) > limit:
                break
            self.advance(min(live))

    # --- state

    def active(self) -> list[str]:
        """Ids of the active cues (waiting, running or paused)."""
        return list(self._runs)

    def is_paused(self, cue_id: str) -> bool:
        run = self._runs.get(cue_id)
        return run is not None and run.clock.paused

    def values(self, cue_id: str) -> dict[str, Any] | None:
        """A sounding cue's values now: levels, rate, position and the gains they add up to (§4.1)."""
        run = self._runs.get(cue_id)
        if run is None or run.sound is None:
            return None
        now = self.now
        p = {k: v.at(now) for k, v in run.params.items()}
        envelope = self._envelope(run)
        main = p["level"] + p.get("panic", 0.0) + p.get("retrigger", 0.0) + envelope
        gains: dict[str, dict[str, float]] = {}
        outputs: dict[str, float] = {}
        for key, value in p.items():
            parts = key.split(".")
            if parts[0] != "outputs":
                continue
            if parts[2] == "level":
                outputs[parts[1]] = value
            else:
                out, channel, file_channel = parts[1], parts[3], parts[4]
                total = value + p[f"outputs.{out}.level"] + main
                gains.setdefault(f"{out}.{channel}", {})[file_channel] = total
        return {
            "level": p["level"],
            "rate": p["rate"],
            "outputs": outputs,
            "envelope": envelope,
            "position": self._position(run, now),
            "gains": gains,
        }

    def look(self, cue_id: str) -> dict[str, Any] | None:
        """A picture's look now: its visual fields as fades have moved them,
        with fade_in / fade_out on its opacity (§4.2). None unless it's a
        video or image cue past its pre-wait."""
        run = self._runs.get(cue_id)
        if run is None or "opacity" not in run.params:
            return None
        p = {k: run.params[k].at(self.now) for k in PICTURE_KEYS}
        return {
            "opacity": min(max(p["opacity"] * self._picture_envelope(run), 0.0), 100.0),
            "position": {"x": p["position.x"], "y": p["position.y"]},
            "scale": {"x": p["scale.x"], "y": p["scale.y"]},
            "rotation": p["rotation"],
        }

    # --- internals: scheduling

    def _at(self, clock: Clock | None, due: float, action: Callable[[], None]) -> Timer:
        timer = Timer(due, action, clock)
        if clock is not None:
            clock.timers = [t for t in clock.timers if not t.cancelled]
            clock.timers.append(timer)
        self._push(timer)
        return timer

    def _push(self, timer: Timer) -> None:
        clock = timer.clock
        if clock is not None and clock.paused:
            return
        when = timer.due if clock is None else clock.to_show(timer.due)
        heapq.heappush(self._heap, (when, next(self._seq), timer, clock.generation if clock else 0))

    def _pause_clock(self, clock: Clock) -> None:
        if not clock.paused:
            clock.paused_at = self.now
            clock.generation += 1

    def _resume_clock(self, clock: Clock) -> None:
        if clock.paused:
            assert clock.paused_at is not None
            clock.offset += self.now - clock.paused_at
            clock.paused_at = None
            clock.generation += 1
            for timer in sorted((t for t in clock.timers if not t.cancelled), key=lambda t: t.due):
                self._push(timer)

    def _emit(self, event: str, **fields: Any) -> None:
        self.events.append({"at": round(self.now, 9), **fields, "event": event})

    # --- internals: structure

    def _cue(self, id: str) -> Cue:
        cue = self._cues.get(id)
        if cue is None:
            raise EngineError(f"no cue {id!r}")
        return cue

    def _continues(self, cue: Cue) -> bool:
        """Whether a cue's own continue setting applies where it is (§5)."""
        parent = self._parent[cue.id]
        return parent is None or parent.mode not in (GroupMode.TIMELINE, GroupMode.PLAYLIST)

    def _next(self, cue: Cue) -> Cue | None:
        sequence = self._sequence[cue.id]
        i = next(i for i, c in enumerate(sequence) if c.id == cue.id)
        return sequence[i + 1] if i + 1 < len(sequence) else None

    def _inside(self, cue_id: str, group: Cue) -> bool:
        """Whether a cue is in a group, at any depth."""
        parent = self._parent.get(cue_id)
        while parent is not None:
            if parent.id == group.id:
                return True
            parent = self._parent[parent.id]
        return False

    def _top_runs(self, pick: Callable[[Run], bool]) -> list[Run]:
        """Picked active runs not inside another picked active run, in show order."""
        runs = [r for r in self._runs.values() if pick(r)]
        ids = {r.id for r in runs}
        top = [r for r in runs if not any(self._inside(r.id, self._cues[i]) for i in ids if i != r.id)]
        order = {cue.id: i for i, cue in enumerate(self.show.walk())}
        return sorted(top, key=lambda r: order[r.id])

    def _runs_in(self, group: Cue) -> list[Run]:
        order = {cue.id: i for i, cue in enumerate(self.show.walk())}
        return sorted((r for r in self._runs.values() if self._inside(r.id, group)), key=lambda r: order[r.id])

    # --- internals: playhead (§2.1)

    def _set_playhead(self, list_id: str, cue_id: str | None) -> None:
        self.playheads[list_id] = cue_id
        self._emit("playhead", list=list_id, cue=cue_id)

    def _after_go(self, cue: Cue) -> str | None:
        if isinstance(cue, GroupCue) and cue.mode is GroupMode.START_FIRST_AND_ENTER and cue.cues:
            return self._after_chain(cue.cues[0])
        return self._after_chain(cue)

    def _after_chain(self, cue: Cue) -> str | None:
        """The first cue after ``cue`` not continued into; out of an entered group at its end."""
        sequence = self._sequence[cue.id]
        i = next(i for i, c in enumerate(sequence) if c.id == cue.id)
        while i + 1 < len(sequence) and sequence[i].continue_mode is not ContinueMode.NONE:
            i += 1
        if i + 1 < len(sequence):
            return sequence[i + 1].id
        parent = self._parent[cue.id]
        return self._after_chain(parent) if parent is not None else None

    # --- internals: a cue's life (§3)

    def _action(self, run: Run) -> None:
        run.acting = True
        cue = run.cue
        self._emit("action", cue=cue.id)
        armed = cue.armed
        local = run.clock.local(self.now)

        def end_after(duration: float) -> None:
            if duration == 0:
                self._end(run)
            elif duration < INF:
                run.timers.append(self._at(run.clock, local + duration, lambda: self._end(run)))

        if isinstance(cue, (MemoCue,)):
            end_after(0)
        elif isinstance(cue, ScriptCue):
            if armed:
                self._run_script(cue)
            if self._runs.get(run.id) is run:  # the script may have stopped or restarted its own cue
                end_after(0)
        elif isinstance(cue, WaitCue):
            end_after(cue.duration)
        elif isinstance(cue, (StartCue, StopCue, PauseCue)):
            if armed:
                {StartCue: self.start, StopCue: self.stop, PauseCue: self.pause}[type(cue)](cue.target)
            if run.id in self._runs and self._runs[run.id] is run:
                end_after(0)
        elif isinstance(cue, FadeCue):
            if armed:
                self._start_fade(run, cue)
            end_after(cue.duration)
        elif isinstance(cue, GroupCue):
            started = self._start_group(run, cue) if armed else False
            if not started:
                end_after(0)
        elif isinstance(cue, PlaybackCue):
            self._start_sound(run, cue)
            if isinstance(cue, VisualCue):
                self._start_picture(run, cue)
            if isinstance(cue, VideoCue) and cue.hold_last_frame:
                if run.end_timer:
                    run.end_timer.cancel()
                run.end_timer = None
        elif isinstance(cue, ImageCue):
            self._start_picture(run, cue)
            end_after(INF if cue.duration is None else cue.duration)
        elif isinstance(cue, LightCue):
            up = cue.duration if cue.up is None else cue.up
            down = cue.duration if cue.down is None else cue.down
            end_after(max(up, down))
        else:  # pragma: no cover - every cue type is handled above
            end_after(0)

    def _run_script(self, cue: ScriptCue) -> None:
        """Run a script cue's script (§4.4). An error ends the script, not the show."""
        try:
            script.run(cue.code, cue.label(), _ScriptHost(self, cue))
        except script.ScriptError as e:
            self.errors.append({"at": round(self.now, 9), "cue": cue.id, "message": str(e)})
            self._emit("error", cue=cue.id)

    def _end(self, run: Run) -> None:
        """A run's natural end."""
        if self._runs.get(run.id) is not run:
            return
        self._finish(run)
        self._emit("end", cue=run.id)
        cue = run.cue
        self._fire_cue_triggers(run.id, CueEvent.END)
        if cue.continue_mode is ContinueMode.AUTO_FOLLOW and self._continues(cue):
            self._continue(run, Clock(self.now), cue.post_wait, owned=False)
        scope = run.scope
        if scope is not None and isinstance(scope.cue, GroupCue) and scope.cue.mode is GroupMode.PLAYLIST:
            if self._parent[run.id] is scope.cue and (nxt := self._next(cue)) is not None:
                self._schedule_start(nxt.id, "playlist", scope, Clock(self.now), 0.0)
        self._check_group(scope)

    def _finish(self, run: Run) -> None:
        """Take a run out: cancel its timers and settle anything it was fading."""
        del self._runs[run.id]
        for timer in run.timers:
            timer.cancel()
        if run.end_timer:
            run.end_timer.cancel()
        for target, key in run.faded:
            param = target.params.get(key)
            if param is not None and param.ramp is not None and param.ramp.fade is run:
                if key == "rate":
                    self._rebase(target)  # note the place before the rate stops moving
                param.settle(self.now)
                if key == "rate":
                    self._rebase(target)
        run.pending = [p for p in run.pending if p in self._pending]

    def _stop(self, run: Run) -> None:
        if self._runs.get(run.id) is not run or run.stopping:
            return
        run.stopping = True
        cue = run.cue
        if isinstance(cue, GroupCue):
            for p in [p for p in self._pending if p.kind != "trigger" and self._inside(p.cue_id, cue)]:
                self._drop(p)
            for inner in self._runs_in(cue):  # a nested group stops its own cues first
                self._stop(inner)
        for p in run.pending:
            self._drop(p)
        self._finish(run)
        self._emit("stopped", cue=run.id)
        self._check_group(run.scope)

    def _stop_everything(self) -> None:
        self._panic = None
        for p in list(self._pending):
            self._drop(p)
        for run in self._top_runs(lambda r: True):
            self._stop(run)

    def _retrigger(self, run: Run, scope: Run | None) -> None:
        """Start a cue that's already active (§3.2)."""
        if run.clock.paused:
            self._resume_run(run)
            return
        mode = run.cue.retrigger or Retrigger.NONE
        if mode is Retrigger.RESTART:
            self._stop(run)
            self.start(run.id, scope)
        elif mode is Retrigger.STOP:
            self._stop(run)
        elif mode is Retrigger.PAUSE:
            self._pause_run(run)
        elif mode is Retrigger.FADE_AND_STOP:
            if run.params:
                start = run.clock.local(self.now)
                self._ramp(run, "retrigger", -INF, FadeCurve.LINEAR,
                           lambda now: (run.clock.local(now) - start) / RETRIGGER_FADE)
            run.timers.append(self._at(run.clock, run.clock.local(self.now) + RETRIGGER_FADE, lambda: self._stop(run)))
        elif mode is Retrigger.DEVAMP and run.sound is not None and run.acting:
            sound = run.sound
            position = self._position(run, self.now)
            sound.needed = (math.floor(position / sound.pass_length + 1e-9) + 1) * sound.pass_length
            self._rebase(run)

    # --- internals: pause (§6)

    def _pause_or_resume(self, id: str, pause: bool) -> None:
        if id in self._lists:
            runs = [r for r in self._runs.values() if r.list_id == id]
            pendings = [p for p in self._pending if p.list_id == id and p.kind != "trigger"]
        else:
            cue = self._cue(id)
            run = self._runs.get(id)
            runs = [run] if run else []
            pendings = []
            if isinstance(cue, GroupCue):
                runs += self._runs_in(cue)
                pendings = [p for p in self._pending if p.kind != "trigger" and self._inside(p.cue_id, cue)]
        for p in pendings:
            (self._pause_clock if pause else self._resume_clock)(p.clock)
        for r in runs:
            (self._pause_run if pause else self._resume_run)(r)

    def _pause_run(self, run: Run) -> None:
        if run.clock.paused:
            return
        # Note every sound's place first: pausing a fade changes how fast a rate moves.
        self._rebase_all()
        self._pause_clock(run.clock)
        self._emit("paused", cue=run.id)
        self._rebase_all()

    def _resume_run(self, run: Run) -> None:
        if not run.clock.paused:
            return
        self._rebase_all()
        self._resume_clock(run.clock)
        self._emit("resumed", cue=run.id)
        self._rebase_all()

    # --- internals: continues and triggers

    def _continue(self, run: Run, clock: Clock, due: float, owned: bool) -> None:
        nxt = self._next(run.cue)
        if nxt is None:
            return
        pending = self._schedule_start(nxt.id, "continue", run.scope, clock, due)
        if owned:
            run.pending.append(pending)

    def _schedule_start(self, cue_id: str, kind: str, scope: Run | None, clock: Clock, due: float) -> Pending:
        pending = Pending(cue_id, kind, scope, self._list_of[cue_id], clock)
        self._pending.append(pending)

        def fire() -> None:
            if pending in self._pending:
                self._pending.remove(pending)
                self.start(cue_id, scope)
                self._check_group(scope)

        pending.timer = self._at(clock, due, fire)
        return pending

    def _drop(self, pending: Pending) -> None:
        if pending in self._pending:
            self._pending.remove(pending)
            if pending.timer:
                pending.timer.cancel()

    def _fire_cue_triggers(self, cue_id: str, event: CueEvent) -> None:
        for target, offset in self._cue_triggers.get((cue_id, event), []):
            self._schedule_start(target, "trigger", None, Clock(self.now), offset)

    # --- internals: groups (§5)

    def _start_group(self, run: Run, cue: GroupCue) -> bool:
        if not cue.cues:
            return False
        if cue.mode is GroupMode.TIMELINE:
            for child in cue.cues:
                self.start(child.id, run)
        elif cue.mode is GroupMode.START_RANDOM:
            bag = self._bags.get(cue.id) or [c.id for c in cue.cues]
            choice = self._random.choice(bag)
            self._bags[cue.id] = [c for c in bag if c != choice]
            self.start(choice, run)
        else:
            self.start(cue.cues[0].id, run)
        self._check_group(run)
        return True

    def _check_group(self, group: Run | None) -> None:
        """End a group run once nothing it started is active or due (§5)."""
        if group is None or group.stopping or not group.acting or self._runs.get(group.id) is not group:
            return
        if any(r.scope is group for r in self._runs.values()):
            return
        if any(p.scope is group and p.kind != "trigger" for p in self._pending):
            return
        self._end(group)

    # --- internals: sound (§4.1, §4.2)

    def _start_sound(self, run: Run, cue: PlaybackCue) -> None:
        info = self._media_info(cue)
        channels = cue.file_channels or info.channels
        end = info.length if cue.end is None else min(cue.end, info.length)
        pass_length = end - cue.start
        if pass_length <= 0:
            raise EngineError(f"{cue.label()}: starts at or after the end of its file")
        needed = INF if cue.loop else pass_length * cue.play_count
        run.sound = Sound(pass_length, needed, channels, 0.0, self.now)
        run.params["level"] = Param(cue.level if cue.armed else -INF)  # disarmed: silent, same timing
        run.params["rate"] = Param(cue.rate)
        outputs = self.show.audio.outputs
        sends = cue.outputs or ({outputs[0].id: None} if outputs else {})
        for out_id, send in sends.items():
            output = self.show.audio.output(out_id)
            if output is None:
                continue
            run.params[f"outputs.{out_id}.level"] = Param(send.level if send and send.level is not None else 0.0)
            matrix = send.matrix if send and send.matrix is not None else default_matrix(channels, output.channels)
            for channel, sources in matrix.items():
                for file_channel, db in sources.items():
                    run.params[f"outputs.{out_id}.matrix.{channel}.{file_channel}"] = Param(db)
        if not outputs:
            run.params["outputs.default.level"] = Param(0.0)
            for i in range(1, channels + 1):
                run.params[f"outputs.default.matrix.{i}.{i}"] = Param(0.0)
        self._rebase(run)

    def _rate_slope(self, run: Run) -> tuple[Ramp | None, float]:
        """The rate ramp, and how fast its progress moves now (per show second)."""
        ramp = run.params["rate"].ramp
        if ramp is None or ramp.fade is None:
            return None, 0.0
        fade = ramp.fade
        assert isinstance(fade.cue, FadeCue)
        if fade.clock.paused or fade.cue.duration == 0:
            return ramp, 0.0
        return ramp, 1.0 / fade.cue.duration

    def _position(self, run: Run, now: float) -> float:
        """File seconds played (across passes) at ``now``."""
        sound = run.sound
        assert sound is not None
        if run.clock.paused or now <= sound.since:
            return sound.position
        dt = now - sound.since
        ramp, slope = self._rate_slope(run)
        rate = run.params["rate"]
        if ramp is None or slope == 0:
            return sound.position + rate.at(sound.since) * dt
        p0 = ramp.progress(sound.since)
        if p0 >= 1:
            return sound.position + ramp.end * dt
        p1 = min(p0 + slope * dt, 1.0)
        inside = (p1 - p0) / slope
        span = ramp.end - ramp.start
        moving = ramp.start * inside + span * (shape_integral(ramp.curve, p1) - shape_integral(ramp.curve, p0)) / slope
        return sound.position + moving + ramp.end * (dt - inside)

    def _rebase(self, run: Run) -> None:
        """Note where a sound is, and (re)schedule its end."""
        sound = run.sound
        if sound is None:
            return
        sound.position = self._position(run, self.now)
        sound.since = self.now
        if run.end_timer:
            run.end_timer.cancel()
            run.end_timer = None
        if run.clock.paused or sound.needed == INF or (isinstance(run.cue, VideoCue) and run.cue.hold_last_frame):
            return
        left = sound.needed - sound.position
        if left <= 1e-12:
            run.end_timer = self._at(None, self.now, lambda: self._end(run))
            return
        ramp, slope = self._rate_slope(run)
        cap = 0.0 if ramp is None or slope == 0 else (1.0 - ramp.progress(self.now)) / slope
        if cap <= 0:
            dt = left / run.params["rate"].at(self.now)
        else:
            assert ramp is not None
            if self._position(run, self.now + cap) - sound.position >= left:
                lo, hi = 0.0, cap
                for _ in range(200):
                    mid = (lo + hi) / 2
                    if self._position(run, self.now + mid) - sound.position >= left:
                        hi = mid
                    else:
                        lo = mid
                dt = hi
            else:
                dt = cap + (left - (self._position(run, self.now + cap) - sound.position)) / ramp.end
        run.end_timer = self._at(None, self.now + dt, lambda: self._end(run))

    def _rebase_all(self) -> None:
        for run in list(self._runs.values()):
            if run.sound is not None and run.acting:
                self._rebase(run)

    def _remaining(self, run: Run) -> float:
        """Action time left, if it played on without pauses (INF if it never ends)."""
        timer = run.end_timer
        if timer is None or timer.cancelled:
            sound = run.sound
            if sound is None or sound.needed == INF:
                return INF
            return (sound.needed - sound.position) / run.params["rate"].at(self.now)
        return timer.due - self.now

    def _envelope(self, run: Run) -> float:
        """fade_in / fade_out, in dB (§4.1)."""
        cue = run.cue
        assert isinstance(cue, PlaybackCue)
        sound = run.sound
        assert sound is not None
        played = run.clock.local(self.now) - cue.pre_wait
        db = 0.0
        if cue.fade_in and played < cue.fade_in:
            db += FLOOR_DB * (1 - shape(FadeCurve.S_CURVE, played / cue.fade_in))
        if cue.fade_out and not cue.loop:
            left = self._remaining(run)
            if left < cue.fade_out:
                db += FLOOR_DB * (1 - shape(FadeCurve.S_CURVE, left / cue.fade_out))
        return -INF if db <= FLOOR_DB else db

    # --- internals: pictures (§4.2)

    def _start_picture(self, run: Run, cue: VisualCue) -> None:
        values = (cue.opacity if cue.armed else 0.0,  # disarmed: unseen, same timing
                  cue.position.x, cue.position.y, cue.scale.x, cue.scale.y, cue.rotation)
        for key, value in zip(PICTURE_KEYS, values, strict=True):
            run.params[key] = Param(value)

    def _picture_envelope(self, run: Run) -> float:
        """fade_in / fade_out on a picture: a factor on its opacity, 0-1 (§4.2)."""
        cue = run.cue
        assert isinstance(cue, VisualCue)
        played = run.clock.local(self.now) - cue.pre_wait
        k = 1.0
        if cue.fade_in and played < cue.fade_in:
            k *= shape(FadeCurve.S_CURVE, played / cue.fade_in)
        looped = isinstance(cue, VideoCue) and cue.loop
        if cue.fade_out and not looped:
            if run.sound is not None:
                left = self._remaining(run)
            else:
                assert isinstance(cue, ImageCue)
                left = INF if cue.duration is None else cue.duration - played
            if left < cue.fade_out:
                k *= shape(FadeCurve.S_CURVE, left / cue.fade_out)
        return k

    def _ramp(self, run: Run, key: str, end: float, curve: FadeCurve, progress: Callable[[float], float],
              fade: Run | None = None, relative: bool = False) -> None:
        param = run.params.get(key)
        if param is None:
            if key in ("panic", "retrigger"):
                param = run.params[key] = Param(0.0)
            elif ".matrix." in key and f"outputs.{key.split('.')[1]}.level" in run.params:
                param = run.params[key] = Param(-INF)  # a new crosspoint
            else:
                return  # an output the cue doesn't send to
        if key == "rate":
            self._rebase(run)  # note the place before the rate starts moving differently
        param.settle(self.now)
        start = param.value
        if relative:
            # Rates and scales multiply; levels (dB), opacity, position and rotation add.
            multiplies = key == "rate" or key.startswith("scale.")
            end = start * end if multiplies else start + end
        if key == "opacity":
            end = min(max(end, 0.0), 100.0)
        param.ramp = Ramp(start, end, curve, progress, db=_is_level(key), fade=fade)
        if fade is not None:
            fade.faded.append((run, key))
        if key == "rate":
            self._rebase(run)

    def _start_fade(self, fade: Run, cue: FadeCue) -> None:
        targets = self._fade_targets(cue.target)
        local0 = fade.clock.local(self.now)
        duration = cue.duration

        def progress(now: float) -> float:
            if duration == 0:
                return 1.0
            return (fade.clock.local(now) - local0) / duration

        changes: dict[str, float] = {}
        if cue.level is not None:
            changes["level"] = cue.level
        if cue.rate is not None:
            changes["rate"] = cue.rate
        for out_id, send in cue.outputs.items():
            if send.level is not None:
                changes[f"outputs.{out_id}.level"] = send.level
            for channel, sources in (send.matrix or {}).items():
                for file_channel, db in sources.items():
                    changes[f"outputs.{out_id}.matrix.{channel}.{file_channel}"] = db
        if cue.opacity is not None:
            changes["opacity"] = cue.opacity
        if cue.position is not None:
            changes["position.x"], changes["position.y"] = cue.position.x, cue.position.y
        if cue.scale is not None:
            changes["scale.x"], changes["scale.y"] = cue.scale.x, cue.scale.y
        if cue.rotation is not None:
            changes["rotation"] = cue.rotation
        relative = cue.mode is FadeMode.RELATIVE
        for target in targets:
            for key, value in changes.items():
                self._ramp(target, key, value, cue.curve, progress, fade=fade, relative=relative)
        def stop_targets() -> None:
            for target in targets:
                if self._runs.get(target.id) is target:
                    self._stop(target)

        if duration == 0:
            self._settle_fade(fade)
            if cue.stop_target_when_done:
                stop_targets()
            return
        if cue.stop_target_when_done:
            fade.timers.append(self._at(fade.clock, local0 + duration, stop_targets))
        fade.timers.append(self._at(fade.clock, local0 + duration, lambda: self._settle_fade(fade)))

    def _settle_fade(self, fade: Run) -> None:
        for target, key in fade.faded:
            param = target.params.get(key)
            if param is not None and param.ramp is not None and param.ramp.fade is fade:
                if key == "rate":
                    self._rebase(target)
                param.value = param.ramp.end
                param.ramp = None
                if key == "rate":
                    self._rebase(target)

    def _fade_targets(self, target: str) -> list[Run]:
        if target in self._lists:
            runs = [r for r in self._runs.values() if r.list_id == target]
        else:
            cue = self._cue(target)
            run = self._runs.get(target)
            runs = ([run] if run else []) + (self._runs_in(cue) if isinstance(cue, GroupCue) else [])
        return [r for r in runs if r.params]  # with a sound, a picture or both


# --- Conformance cases -------------------------------------------------------


class _ScriptHost:
    """The ``show`` table of a script cue's run (RUNTIME.md §4.4)."""

    def __init__(self, engine: Engine, cue: ScriptCue) -> None:
        self.engine = engine
        self.cue = cue

    def _list(self, id: str) -> str:
        if id not in self.engine._lists:
            raise script.ScriptError(f"no cue list {id!r}")
        return id

    def _target(self, id: str) -> str:
        if id not in self.engine._lists and id not in self.engine._cues:
            raise script.ScriptError(f"no cue or cue list {id!r}")
        return id

    def go(self, list_id: str) -> None:
        self.engine.go(self._list(list_id))

    def start(self, id: str) -> None:
        self.engine.start(self._target(id))

    def stop(self, id: str) -> None:
        self.engine.stop(self._target(id))

    def pause(self, id: str) -> None:
        self.engine.pause(self._target(id))

    def resume(self, id: str) -> None:
        self.engine.resume(self._target(id))

    def standby(self, list_id: str, cue_id: str | None) -> None:
        self._list(list_id)
        if cue_id is not None and self.engine._list_of.get(cue_id) != list_id:
            raise script.ScriptError(f"no cue {cue_id!r} in cue list {list_id!r}")
        self.engine.set_playhead(list_id, cue_id)

    def state(self, id: str) -> str:
        if id not in self.engine._cues:
            raise script.ScriptError(f"no cue {id!r}")
        run = self.engine._runs.get(id)
        if run is None:
            return "idle"
        if run.clock.paused:
            return "paused"
        return "running" if run.acting else "waiting"

    def cues(self, id: str) -> list[str]:
        if id in self.engine._lists:
            return [c.id for c in self.engine._lists[id].cues]
        cue = self.engine._cues.get(id)
        if not isinstance(cue, GroupCue):
            raise script.ScriptError(f"no group or cue list {id!r}")
        return [c.id for c in cue.cues]

    def log(self, text: str) -> None:
        self.engine._emit("log", cue=self.cue.id, text=text)

    def random(self) -> float:
        return self.engine._random.random()


def run_case(case: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Run a conformance case (see RUNTIME.md §10) and return its events."""
    show = Show.model_validate(case["show"])
    engine = Engine(show, media=case.get("media") or {}, seed=case.get("seed", 0),
                    panic_time=case.get("panic_time", PANIC_TIME))
    for step in sorted(case.get("script", []), key=lambda s: s["at"]):
        engine.advance(float(step["at"]))
        _do(engine, step)
    engine.run_until_idle(limit=float(case.get("until", 3600)))
    return engine.events


def _do(engine: Engine, step: Mapping[str, Any]) -> None:
    actions: dict[str, Callable[[Any], None]] = {
        "go": engine.go,
        "start": engine.start,
        "stop": engine.stop,
        "pause": engine.pause,
        "resume": engine.resume,
        "key": engine.key,
        "stop_all": lambda _: engine.stop_all(),
        "playhead": lambda v: [engine.set_playhead(k, c) for k, c in v.items()],
        "probe": lambda cue: engine.events.append(
            {"at": round(engine.now, 9), "cue": cue, "event": "values", **(engine.values(cue) or {})}
        ),
        "look": lambda cue: engine.events.append(
            {"at": round(engine.now, 9), "cue": cue, "event": "look", **(engine.look(cue) or {})}
        ),
    }
    for key, value in step.items():
        if key == "at":
            continue
        if key not in actions:
            raise EngineError(f"unknown script step {key!r}")
        actions[key](value)


def iter_case_files(root: str) -> Iterator[str]:
    import os

    for name in sorted(os.listdir(root)):
        if name.endswith((".yaml", ".yml")):
            yield os.path.join(root, name)
