# QLab exporter video test

A small show for checking the exporter's video and image support against a
real copy of QLab 5. It's separate from `../qlab-test/` so a problem here
doesn't block the audio test.

## Run it

1. Copy this whole folder (`show.applescript` and `media/`) to the Mac.
2. In QLab 5, make a new workspace.
3. In Workspace Settings > Video, check the stage:
   - It must be named **Stage 1** and be **1920 x 1080**. If yours has
     another name, rename it, or change `x-qlab: stage:` in `show.yaml` and
     export again.
   - Send it to a second display, or a window, so you can watch.
4. The default audio patch needs 2 cue outputs (left and right).
5. Open `show.applescript` in Script Editor, click Run, and choose this
   folder when asked. You should see "cutey: made 6 cues."

To regenerate the media (needs ffmpeg) or the script:

```sh
python3 examples/qlab-video-test/make_media.py
cutey export qlab examples/qlab-video-test/show.yaml -o examples/qlab-video-test/show.applescript
```

## What to check

Most video property names came from a summary of QLab's dictionary rather
than its exact text, so expect some to need fixing. If the script doesn't
compile, note the line it stops on.

**Compiles and runs**
- [ ] Compiles. If not, which line?
- [ ] Runs to the end with "made 6 cues".
- [ ] Cues 1, 2, 3 and 5 are video cues on Stage 1. Cues 4 and 6 are fades targeting 2 and 5.

**Cue 1: the clip**
- [ ] "Fill stage" is on, with the style set to fit: the picture fits the stage.
- [ ] "Hold at end" is on: the last frame stays up.
- [ ] Audio at -6 dB, 440 Hz left and 660 Hz right.

**Cue 2: bars, small**
- [ ] Fill stage off. Scale 0.5. Opacity 80%. Layer 900.
- [ ] It sits **right of and above** center (translation 400, 200 in QLab's
      inspector). If it's below center, QLab's y points down after all.

**Cue 3: bars, stretched**
- [ ] Fill stage on, style stretch: covers the stage, distorted. Opacity 50%. Layer 100 (behind cue 2).
- [ ] Expected warnings in the script header: rotation and the 10 s duration.

**Cue 4: fade of cue 2**
- [ ] Opacity, translation, scale and rotation are all checked in the fade.
- [ ] Run 2 then 4: the bars move to the center, grow to full size, become
      opaque, and tilt **clockwise** by 15 degrees. If they tilt
      counterclockwise, the rotation sign is the wrong way round.

**Cue 5: squashed clip**
- [ ] Fill stage off; scale x 1, y 0.5 with "preserve aspect ratio" off.
- [ ] Plays from 1 s to 4 s, looping, at half speed (preserve pitch on).

**Cue 6: fade out cue 5**
- [ ] Opacity to 0 and main level to -inf, then cue 5 stops.
