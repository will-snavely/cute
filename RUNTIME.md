# cute runtime semantics

What it means to *run* a cute show: when each cue starts, what it does, and
when it ends. Exporters translate a show into another tool's terms; a player
(such as `cute-player`) does exactly what this document says. Where the two
differ, this document is right and the exporter warns.

Status: **draft, format version 1**. Covers the cue engine and audio. Lighting
and video are outlined at the end and filled in when players support them.

Words: **must** is required of a player; **should** is strongly recommended.

## 1. Time

- Every time is in seconds on one **show clock**, which runs from when the
  player loads the show and never jumps. A player should drive it from the
  audio device's sample clock, so that sound, lighting and video stay in step
  with what is heard.
- Times in this document are exact. A real player must start sound at the
  computed time to within one audio buffer, and should start sounds scheduled
  for the same instant on the same sample.
- Pausing a cue freezes only that cue's own times (see §6); the show clock keeps
  running.

## 2. Cue lists and the playhead

- Each cue list has its own **playhead**: the cue that the next GO on that list
  will start (the "standby" cue). When a show loads, each playhead is on the
  list's first cue. An empty list has no playhead.
- A **sequence** is a cue list's cues, or a group's cues: the cues that
  `continue` links and that a playhead steps through.
- **GO** on a list starts the cue at its playhead, then moves the playhead
  (§2.1). GO with no playhead does nothing.
- The operator can also put the playhead on any cue of a list, or **start** a
  cue directly; starting a cue directly doesn't move the playhead.
- Triggers (§7) start cues without moving the playhead.

### 2.1 Where the playhead goes after GO

After GO starts cue *C*, the playhead moves to the first cue after *C* in
*C*'s sequence that **isn't continued into**: it skips every cue that *C* (or
a cue it continues into) will start through `auto_continue` or `auto_follow`.
If the sequence ends first:

- in a cue list, the playhead goes past the end (no playhead; GO does nothing);
- in a group the playhead entered (§5, `start_first_and_enter`), it moves to
  the cue after the group in the group's own sequence, by the same rule.

A group in any other mode is one step: the playhead goes past it.

## 3. A cue's life

A cue is **idle**, **waiting** (in its pre-wait), **running**, or **paused**.

1. **Start.** The cue is started at time *t* (by GO, by `continue`, by a
   trigger, or by a start cue). If it is already waiting, running or paused,
   see §3.2 instead.
2. **Pre-wait.** It waits `pre_wait` seconds. At *t + pre_wait* its **action**
   begins: what the cue does (§4).
3. **End.** It ends when its action is complete (§4), or when it is stopped.
   It's idle again.

A cue that is waiting, running or paused is **active**.

`armed: false` (disarmed): the cue goes through the same steps and times, and
its `continue` and cue triggers work as usual, but its action does nothing.
It ends at the time its action would have.

### 3.1 Continue

`continue` starts the **next cue in the same sequence** (none after the last):

| `continue`      | the next cue starts at                                    |
|-----------------|-----------------------------------------------------------|
| `none`          | never: it waits for a GO                                  |
| `auto_continue` | *action start + post_wait* (that is, *t + pre_wait + post_wait*) |
| `auto_follow`   | *end + post_wait*                                         |

- It happens once per start of the cue.
- If the cue is stopped before that time, the next cue is not started.
- `auto_follow` waits for the action's natural end; a cue whose action never
  ends (a looping sound) never continues by `auto_follow`.
- A disarmed cue still continues.

### 3.2 Starting an active cue (`retrigger`)

| `retrigger`     | starting a cue that is already active...                  |
|-----------------|-----------------------------------------------------------|
| `none`          | does nothing (the default when omitted)                   |
| `restart`       | stops it (§6) and starts it again                         |
| `stop`          | stops it                                                  |
| `pause`         | pauses it                                                 |
| `fade_and_stop` | fades its sound to silence over 1 second, then stops it   |
| `devamp`        | stops it looping: the current pass plays to its end, then the cue ends |

Whatever `retrigger` says, starting a **paused** cue resumes it (§6).

## 4. Actions

How long each action lasts, from action start to end:

| cue      | action                                                     | lasts              |
|----------|------------------------------------------------------------|--------------------|
| `memo`   | nothing                                                    | 0                  |
| `wait`   | nothing                                                    | `duration`         |
| `start`  | starts its target (§6)                                     | 0                  |
| `stop`   | stops its target (§6)                                      | 0                  |
| `pause`  | pauses its target (§6)                                     | 0                  |
| `fade`   | fades its target (§4.2)                                    | `duration`         |
| `group`  | starts its cues (§5)                                       | until they're done (§5) |
| `audio`  | plays its file (§4.1)                                      | the playback (§4.1)|
| `script` | runs its script (§4.4)                                     | 0                  |
| `light`, `video`, `image` | see §9                            |                    |

A cue whose action lasts 0 ends at the moment its action starts; its
`auto_follow` (if any) then counts from that moment.

### 4.1 Audio cues

**The file** is the cue's `file`, or `<media_dir>/<name from its source>`,
relative to the show file. A player must play only local files: it never
downloads during a show (use `cute media fetch` beforehand). If `sha256` is
given, the player should check it before the show (§8).

**What plays.** The file from `start` to `end` (the file's end if omitted),
`play_count` times in a row with no gap, or over and over if `loop`. Each
pass takes *(end − start) / rate* seconds; the action lasts `play_count`
passes, or forever with `loop`.

- `rate` changes speed. With `preserve_pitch` the pitch stays the same; a
  player that can't do that must say so before the show (§8), then play with
  the pitch shifted.

**Level.** A sound's gain on its way from a file channel to an output channel
is the sum, in dB, of:

- the matrix entry for that file channel and output channel (§4.1.1),
- the send's `level` for that output (0 if omitted),
- the cue's main `level`,
- the fade-in/fade-out envelope, and any fade cue's changes to the above.

Signals that meet in an output channel are added together. Then each output
channel feeds the device channels its device routes give.

**Fade in and out.** `fade_in`: the envelope goes from silence up to 0 dB
over the first `fade_in` seconds of the action. `fade_out`: it goes down to
silence over the last `fade_out` seconds of the final pass, so that it is
silent when the action ends. Neither applies with `loop` (no final pass), or
when the cue is stopped. The envelope uses the `s_curve` shape (§4.2).

#### 4.1.1 Routing

- `outputs` maps output id → send; each send gives a level and optionally a
  matrix (output channel ← {file channel: dB}).
- A send with no matrix uses the **default matrix**:
  - a one-channel file goes to every channel of the output;
  - into a one-channel output, every file channel is summed at −3 dB;
  - otherwise file channels pair up with the output's channels in order, and
    extra channels on either side go unused.
- A cue with no `outputs` plays to the show's **first audio output** with the
  default matrix. A show with no audio outputs plays to the player's default
  device: channels pair up in order, as above.

### 4.2 Fade cues

A fade cue changes the target's current values to new ones over `duration`.

- **What changes.** Only the fields the fade gives. Sound: `level` (main
  level), the levels and matrix entries in `outputs`, and `rate`. Picture:
  `opacity`, `position` and `scale` (each a whole point: both x and y
  change) and `rotation` (§4.3). Everything else is left as it is. When a
  group or cue list is faded, each cue gets the fields it has: an audio cue
  skips the picture fields, an image cue the sound fields.
- **mode.** `absolute`: fade to the given values. `relative`: fade by the
  given amounts. Levels (dB), opacity, position and rotation are added;
  rate and scale are multiplied.
- **Shape.** Let *p* run from 0 to 1 across the duration. `linear` uses *p*;
  `s_curve` uses *p² (3 − 2p)*. Levels move in dB, with −inf treated as
  −120 dB along the way and as silence at the end. Every other value moves
  in its own units (opacity in percent, position in pixels, rotation in
  degrees).
- **Target.** An audio, video or image cue that is active and past its
  pre-wait when the fade's action starts. If the target is a group, every
  such cue active inside it at that moment (at any depth). If the target is
  a cue list, every such cue in the list. A target that isn't active is left
  alone, and the fade still lasts `duration`.
- **Overlap.** If a newer fade changes the same value of the same cue, the
  newer fade takes over from the value at that moment; the older one stops
  changing that value.
- **`stop_target_when_done`.** When the fade's action ends, it stops the
  targets it faded (§6).
- If the fade cue is stopped, its values stay where they got to.
- A fade's changes stay with the cue for the rest of that run; the next time
  the cue starts, it starts from its own fields again.

### 4.3 Pictures

A video or image cue's picture has values, as a sound has levels: from its
action on, its **look** is its `opacity` (0–100), `position`, `scale` and
`rotation`, starting from its own fields and moved by fade cues (§4.2).

- **Opacity** stays within 0–100: a fade to more than 100, or a relative
  fade past either end, stops there.
- **Fade in and out.** `fade_in` takes the picture up from nothing (black)
  over the first `fade_in` seconds of the action; `fade_out` takes it down
  to nothing over the last `fade_out` seconds of the final pass (a video)
  or of `duration` (an image), so that it is gone when the action ends.
  Both use the `s_curve` shape and multiply the opacity. As for sound,
  neither applies with `loop`, when the cue is stopped, or (`fade_out`) to
  an image with no `duration`.
- A disarmed video or image cue runs with opacity 0: unseen, same timing.
- Pausing a picture cue freezes its fade in and out; a fade cue moving it
  freezes only when the fade cue itself is paused (as for sound).
- How a player draws the look (stages, layers, fit) is §9.

### 4.4 Script cues

A script cue's `code` is a short program in its `language`. The only
language is `luau` ([Luau](https://luau.org), the sandboxed dialect of Lua).
A script can drive the show and nothing else: it starts, stops and pauses
cues as start, stop and pause cues do, and decides which ones at run time.

```yaml
- type: script
  id: pick
  code: |
    if math.random(2) == 1 then show.start("rain") else show.start("thunder") end
```

**Running.** At action start the script runs to completion, in no show
time; the action lasts 0. Each call takes effect at once, in the order the
calls are made, as if a start, stop or pause cue had run at that moment
(§6). Starting a cue from a script never moves a playhead; only
`show.go` and `show.standby` do. A disarmed script cue doesn't run its
script.

A cue that a script starts gets to its action after the script has
finished, even with no pre-wait (starting a cue schedules its action,
§10), so `show.state` says `"waiting"` for it until then. If the script
stops or restarts its own cue, its run ends there as any stopped cue's
does.

**What a script can call** is the `show` table:

| call                      | does                                                        |
|---------------------------|-------------------------------------------------------------|
| `show.go(list)`           | GO on the list (§2)                                         |
| `show.start(id)`          | starts a cue or list (§6)                                   |
| `show.stop(id)`           | stops it (§6)                                               |
| `show.pause(id)`          | pauses it (§6)                                              |
| `show.resume(id)`         | resumes it if it's paused (§6)                              |
| `show.standby(list, cue)` | puts the list's playhead on the cue (`nil`: past the end)   |
| `show.state(id)`          | `"idle"`, `"waiting"` (in its pre-wait), `"running"` or `"paused"` |
| `show.cues(id)`           | the ids of a group's or list's cues, in order (a new table) |
| `show.log(...)`           | writes its arguments to the player's log; `print` does too  |

- `math.random` uses the player's random generator; there is no
  `math.randomseed`.
- `show.state` takes a cue or group; `show.cues` a group or cue list. A
  cue id is a string; anything else is an error.
- Besides `show`, a script has only these: `assert`, `error`, `ipairs`,
  `next`, `pairs`, `pcall`, `xpcall`, `select`, `tonumber`, `tostring`,
  `type`, `unpack`, `rawequal`, `rawget`, `rawset`, `rawlen`,
  `getmetatable`, `setmetatable`, and the `string`, `table`, `math`,
  `utf8` and `bit32` libraries.
- A player must not give a script anything else: no `os`, `io`, `require`,
  `load`, `loadstring`, `dofile`, `debug`, `getfenv` or `setfenv`, no files,
  network, processes or environment variables, no clock or date, and no way
  into the player beyond the `show` table. A show file is data that people
  pass around; running one must be as safe as playing its sounds.
- Each run starts in a fresh environment: nothing a script sets is kept for
  its next run or seen by another script.

**Errors.** An error ends the script where it happens: a Luau error, a call
with an unknown id or the wrong kind of id (`show.go` on a cue), or a limit
reached. What the script did before it stands. The player tells the
operator, naming the cue, and the show goes on.

**Limits.** A player must stop a script that runs too long or uses too much
memory, and treat it as an error. It should allow about 10 ms of work per
run (counting instructions instead of time is fine, so that a run is the
same on every machine) and about 16 MB of memory. Scripts that start each
other in a loop in no time are caught as any such loop is.

## 5. Groups

Starting a group runs its pre-wait; its action then starts some of its cues:

| `mode`                  | the group's action starts...           | playhead after GO on it |
|-------------------------|----------------------------------------|-------------------------|
| `timeline`              | every cue in it, at once               | past the group          |
| `start_first`           | its first cue                          | past the group          |
| `start_first_and_enter` | its first cue                          | into the group (§2.1)   |
| `start_random`          | one of its cues, chosen at random      | past the group          |
| `playlist`              | its first cue; each next one when the one before ends | past the group |

- In a `timeline` group every cue starts at the group's action start, each
  then running its own pre-wait. In `timeline` and `playlist` groups the
  cues' own `continue` settings are ignored: the group decides when they
  start.
- A disarmed group starts nothing; its action lasts 0.
- In the other modes, the cues inside continue into each other as usual, and
  triggers still work.
- `start_random` should avoid repeating a cue until every other cue in the
  group has been chosen.
- **End.** A group's action ends once no cue the group started is active, nor
  any cue those continued into, nor any cue still due to be started by such a
  continue. An empty group's action lasts 0.
- Stopping, pausing or fading a group acts on every active cue inside it, at
  any depth, and stops its pending continues.

## 6. Start, stop and pause

These are what start, stop and pause cues do, and what the operator's
controls do.

- **Start** a target: start that cue as in §3 (a cue list as a target: GO on
  it).
- **Stop** a cue: it ends now, without its fade-out. Its pending continue is
  cancelled. A stopped group stops everything inside it. A stopped cue list
  stops every active cue in it.
- **Pause** a cue: everything about it freezes: its pre-wait, playback,
  fades, and the count toward its continue. Pausing a group or list pauses
  every active cue inside it.
- **Resume**: starting a paused cue resumes it, and so does the operator's
  resume control. Everything picks up where it was.
- Stopping a paused cue stops it.

The player should also give the operator:

- **Stop all (panic):** fade every sound to silence over a short time (the
  player's setting, 1 second by default), then stop every cue. A second stop
  all during that fade stops everything at once.
- **Pause all / resume all.**

## 7. Triggers

A trigger starts its cue (§3), wherever the playhead is, and never moves the
playhead. Any one of a cue's triggers is enough.

- **`cue`**: fires `offset` seconds after the named cue's `start` (the moment
  it is started, before its pre-wait) or its natural `end` (not when it is
  stopped). Pausing or stopping the named cue doesn't affect a trigger
  that is already due; stop all cancels it.
- **`hotkey`**: fires when the key combination is pressed while the player
  has focus.
- `osc`, `midi`, `timecode`, `wall_clock`: they fire as the format describes;
  players may support them later and must say so before the show if they
  don't (§8).

## 8. Before the show (preflight)

When it loads a show, a player must check, and report everything that will
not work as written, before the first GO:

- the show is valid (`cute validate`'s errors) and the format version is one
  it supports;
- every media file exists, can be decoded, and matches its `sha256` if given;
- every audio device the show routes to is present, with enough channels
  (a player may let the operator map the show's devices to this machine's);
- any feature the show uses that the player doesn't support (§9, triggers,
  `preserve_pitch`, a script `language`), naming the cues;
- every script compiles (§4.4), naming the cue and line of any error.

A player should also list the show's script cues, so the operator knows
what in the show decides at run time. Since a script can only drive the
show (§4.4), a player needn't ask the operator to trust the file.

A player should load the start of every sound ahead of time, so a GO never
waits on the disk.

## 9. Later: lighting and video

- **Lighting** (`light` cues): the tracking model of `cute.lighting` (levels
  0–100, values that track from cue to cue, home values), fading from the
  current output over `up` / `down` times. The action lasts
  max(`up`, `down`). Output by Art-Net, sACN or a USB interface.
- **Video and image** cues: as described in DESIGN.md (stages, displays,
  layers, fit), with the look of §4.3; `video` cues also have all of §4.1,
  and with `hold_last_frame` their action lasts until stopped. An image's
  action lasts `duration`, or until stopped if omitted.

## 10. Conformance tests

`conformance/` holds cases that any player's engine must pass. Each case is a
YAML file:

```yaml
name: auto_continue counts from the action start
show:            # a cute show, inline
  cute: 1
  cue_lists:
    - id: main
      cues:
        - {type: wait, id: a, duration: 2, pre_wait: 1, continue: auto_continue, post_wait: 0.5}
        - {type: memo, id: b}
script:          # what the operator does, and when
  - {at: 0, go: main}
expect:          # every event, in order
  - {at: 0,   cue: a, event: start}
  - {at: 0,   list: main, event: playhead, cue: null}
  - {at: 1,   cue: a, event: action}
  - {at: 1.5, cue: b, event: start}
  - {at: 1.5, cue: b, event: action}
  - {at: 1.5, cue: b, event: end}
  - {at: 3,   cue: a, event: end}
```

- **Script steps:** `go: <list>`, `start: <cue or list>`, `stop: <cue or list>`,
  `pause: <cue or list>`, `resume: <cue or list>`, `playhead: {<list>: <cue>}`,
  `stop_all`, `key: <hotkey>`, and `probe: <cue>`, which records a sounding
  cue's values as a `values` event: `level`, `rate`, `outputs` (send levels),
  `envelope`, `position` (file seconds played, across passes) and `gains`
  (`"output.channel": {file channel: dB}`); and `look: <cue>`, which records
  a picture's look (§4.3) as a `look` event: `opacity`, `position: {x, y}`,
  `scale: {x, y}` and `rotation`. A case checks only the values it lists.
- **Events:** `start`, `action`, `end` (natural end), `stopped`, `paused`,
  `resumed`, `playhead` (the list's new playhead cue, or null), `values`
  and `look`; and for script cues, `log` (`text`: what `show.log` or
  `print` wrote, its arguments joined by tabs) and `error` (the script
  failed or reached a limit; the message isn't compared, since it differs
  between players).
- **Order.** Things due at the same time happen in the order they were
  scheduled, and a script step happens after everything already due at its
  time. Starting a cue schedules its action (even with no pre-wait), then its
  `auto_continue`, then its cue triggers; a GO's `playhead` event follows the
  started cue's `start` event. A zero-length action ends at once, in the same
  step as its `action` event.
- **Media** in cases is described, not real:
  `media: {a.wav: {length: 10, channels: 2}}`, by the cue's file path.
- Optional: `until` (run no further than this time; default 3600), `seed`
  (for `start_random`) and `panic_time`.
- **Script cues** in cases use only the part of Luau that is also Lua 5.1,
  and their outcomes don't depend on `math.random`, whose generator this
  document doesn't name. They log only strings and whole numbers (Lua 5.1
  and Luau write other numbers differently).
- The reference engine runs scripts with Lua 5.1 (`cute.script`, through
  lupa: `pip install 'cute[script]'`), in the sandbox of §4.4: a new Lua
  state per run capped at 16 MB, the allowlist only, and a budget of 2
  million instructions, enforced in the script's own coroutine so `pcall`
  can't outlast it. It lacks `utf8` and `bit32` and Luau's syntax, and it
  refuses a show whose script doesn't compile as Lua 5.1.
- `cute.runtime` is the reference engine: `run_case()` runs a case, and
  `tests/test_runtime.py` checks every case with it. The expected events in
  the cases were worked out by hand from this document, not copied from the
  engine.

## Decisions made

The format didn't state these; they were chosen with QLab's behavior in mind
(December 2026):

1. `auto_continue`'s post-wait counts from the **action start** (after the
   pre-wait), as in QLab.
2. `auto_follow` honors `post_wait` (QLab ignores it).
3. Default `retrigger` is `none`.
4. `fade_and_stop` (retrigger) fades over 1 second.
5. A cue with no `outputs` plays to the first audio output.
6. In a `timeline` group, the cues' own `continue` settings are ignored.
7. Fades move levels in dB, with −inf as −120 dB along the way.
8. `fade_out` doesn't apply when a cue is stopped.
9. Relative fades multiply scale (as they do rate) and add opacity,
   position and rotation.
10. `fade_in` and `fade_out` fade a picture through its opacity, with the
    same `s_curve` as the sound.
11. Scripts are Luau, run in no show time, and can only drive the show
    (§4.4). Anything that reaches outside the player (commands, files,
    network) is left to a later, separate design in which each machine
    maps names to actions, so that a show file never holds a command.
12. A script error ends that script only; the show goes on.
