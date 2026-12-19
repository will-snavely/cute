# QLab exporter test

A small show that uses every cue type and option the QLab exporter handles,
for checking the generated AppleScript against a real copy of QLab 5.

## Run it

1. Copy this whole folder (`show.applescript` and `media/`) to the Mac.
2. In QLab 5, make a new workspace (File > New Workspace).
3. In Workspace Settings > Audio, check the output patch:
   - It must be named **Patch 1**. If yours has another name, either rename
     it, or change `x-qlab: patch:` in `show.yaml` and export again.
   - Give it **3 cue outputs**: 1 and 2 to the left and right speakers, and
     3 to both.
4. Open `show.applescript` in Script Editor and click Run. When asked,
   choose this folder.
5. You should get a dialog saying "cutey: made 12 cues."

To regenerate the script after changing `show.yaml`:

```sh
cutey export qlab examples/qlab-test/show.yaml -o examples/qlab-test/show.applescript
```

## What to check

Some property names and behaviors couldn't be confirmed from QLab's docs.
If the script doesn't compile or run, note the line it stops on. That's
the main thing to report.

**Script compiles and runs**
- [ ] It compiles (Script Editor's hammer button). If not, which line?
- [ ] It runs to the end and shows the "made 12 cues" dialog.

**Structure**
- [ ] A new cue list "cutey test" holds cues 1, 2, 3, 3.10, 4, 5, 6, 7, 8, 9 in that order.
- [ ] Cue 2 is a timeline group containing 2.1 and an unnumbered memo.
- [ ] The extra empty list QLab started with is the only other cue list.
- [ ] Targets: 3 → 2.1, 4 → 6, 7 → 6, 8 → 6, 9 → 2.

**Cue properties**
- [ ] Cue 1: green, flagged, notes on two lines with the quotes and backslashes intact.
- [ ] The unnumbered memo has no number and is disarmed.
- [ ] Cue 4 auto-continues; cue 6 auto-follows, with a 0.5 s pre wait.
- [ ] Cue 5 is a 2 s wait. Cue 9 has a 1 s post wait. (QLab 5 may have
      dropped post wait; if the inspector has no post wait field, note that.)
- [ ] Cue 2.1 loops forever. Cue 3.10 starts at 0.25 s, ends at 1.25 s, plays twice, rate 1.5, pitch not preserved.
- [ ] Every audio cue uses Patch 1.

**Levels** (open each cue's Audio Levels tab)
- [ ] Cue 2.1: file channel 1 → output 1, channel 2 → output 2, both at 0 dB; both → output 3 at -3 dB; output 3 level -6 dB.
- [ ] Cue 3.10: output 1 and 2 levels -3 dB, but only output 1 gets the file; output 3 silent (-inf).
- [ ] Cue 6: main -6 dB; channels swapped (1 → output 2, 2 → output 1); output 3 silent.
- [ ] Levels written as -120 dB show as -inf.
- [ ] Cue 3: a 4 s fade, only the main level is active (to -inf), "stop target when done" is on.
- [ ] Cue 7: a 1.5 s relative fade, outputs 1 and 2 at -6 dB active, nothing else active.

**Listening**
- [ ] GO on 1, 2: a looping tone, 440 Hz left, 660 Hz right.
- [ ] GO on 3: it fades out over 4 s and stops.
- [ ] GO on 3.10: a short, higher-pitched tone on the left only, twice.
- [ ] GO on 4: after 0.5 s cue 6 plays with channels swapped (660 Hz left).

**Expected warnings** (in the script's header; set these by hand)
- Cue 3.10's 0.5 s fade-in.
- Cue 7's linear curve (QLab's default curve is used).
