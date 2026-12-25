"""The top-level show document."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, ClassVar, Literal

from pydantic import Field, ValidationInfo, model_validator

from cute.model.audio import AudioSetup, PlaybackCue
from cute.model.base import ContinueMode, CueBase, CuteModel, new_id
from cute.model.cues import Cue, FadeCue, GroupCue, ScriptCue, iter_cues
from cute.model.lighting import LightCue, Rig
from cute.model.media import DEFAULT_MEDIA_DIR, FolderFile, FolderName, GoogleDriveFolder, MediaCue
from cute.model.triggers import CueTrigger, TimecodeSettings, TimecodeTrigger, timecode_frames
from cute.model.video import VideoSetup, VisualCue
from cute.units import CueId

FORMAT_VERSION = 1

DEFER_CHECKS = "defer_show_checks"
"""Validation context key: build the show even if show-wide checks fail.

``Show.model_validate(data, context={DEFER_CHECKS: True})`` returns the
show; call ``show.issues()`` to get the problems with the cues they're about.
"""


@dataclass(frozen=True)
class Issue:
    """A show-wide problem or warning, and the cue and field it's about, if any."""

    message: str
    cue_id: str | None = None
    field: str | None = None


class CueList(CuteModel):
    """An ordered list of cues with its own GO button."""

    dump_first: ClassVar[tuple[str, ...]] = ("id",)

    id: CueId = Field(default_factory=new_id)
    name: str = ""
    timecode: TimecodeSettings | None = Field(
        None, description="Timecode input for this list's timecode triggers."
    )
    cues: list[Cue] = Field(default_factory=list)

    def walk(self) -> Iterator[Cue]:
        """Every cue in this list, depth first, including those inside groups."""
        return iter_cues(self.cues)


class Show(CuteModel):
    """A complete show: everything needed to build a workspace in a tool."""

    dump_first: ClassVar[tuple[str, ...]] = ("cute",)

    cute: Literal[1] = Field(FORMAT_VERSION, description="File format version.")
    title: str = ""
    notes: str = ""
    media_dir: Annotated[str, Field(min_length=1)] = Field(
        DEFAULT_MEDIA_DIR,
        description="Where media downloaded from a source URL is stored, relative to the show file.",
    )
    media_folders: dict[FolderName, GoogleDriveFolder] = Field(
        default_factory=dict,
        description="Named folders that cue sources can refer to: {folder: <name>, name: <file>}.",
    )
    audio: AudioSetup = Field(default_factory=AudioSetup)
    video: VideoSetup = Field(default_factory=VideoSetup)
    rig: Rig = Field(default_factory=Rig, description="The lights: fixture types, fixtures and their patch, groups.")
    cue_lists: list[CueList] = Field(default_factory=list)

    # --- finding things

    def walk(self) -> Iterator[Cue]:
        """Every cue in the show, depth first, including those inside groups."""
        for cue_list in self.cue_lists:
            yield from cue_list.walk()

    def find(self, id: str) -> Cue | CueList | None:
        """The cue or cue list with this id, or None."""
        for cue_list in self.cue_lists:
            if cue_list.id == id:
                return cue_list
        return next((cue for cue in self.walk() if cue.id == id), None)

    def sequences(self) -> Iterator[list[Cue]]:
        """Every run of cues the playhead steps through: each list, and each group's cues."""
        for cue_list in self.cue_lists:
            yield cue_list.cues
        for cue in self.walk():
            if isinstance(cue, GroupCue):
                yield cue.cues

    def media_path(self, cue: MediaCue) -> str:
        """Where a cue's file is (or will be once fetched), relative to the show file."""
        return cue.local_file(self.media_dir)

    def media_cues(self) -> Iterator[MediaCue]:
        return (cue for cue in self.walk() if isinstance(cue, MediaCue))

    # --- checks

    def issues(self) -> list[Issue]:
        """Show-wide problems, each with the cue and field it's about.

        Checked when a show is loaded or constructed (unless deferred; see
        DEFER_CHECKS). Call this again after changing a show in place.
        """
        found: list[Issue] = []
        self._identity_issues(found)
        self._target_issues(found)
        self._trigger_issues(found)
        self._media_issues(found)
        self._audio_issues(found)
        self._video_issues(found)
        self._light_issues(found)
        return found

    def warning_issues(self) -> list[Issue]:
        """Things that are allowed but probably mistakes."""
        return self._trigger_loops() + self._light_warnings() + self._script_warnings()

    def problems(self) -> list[str]:
        """The messages of ``issues()``."""
        return [i.message for i in self.issues()]

    def warnings(self) -> list[str]:
        """The messages of ``warning_issues()``."""
        return [i.message for i in self.warning_issues()]

    @staticmethod
    def _add(found: list[Issue], message: str, cue: CueBase | None = None, field: str | None = None) -> None:
        found.append(Issue(message, cue.id if cue is not None else None, field))

    def _identity_issues(self, found: list[Issue]) -> None:
        ids: set[str] = set()
        numbers: dict[str, str] = {}
        for cue_list in self.cue_lists:
            if cue_list.id in ids:
                self._add(found, f"duplicate id {cue_list.id!r}")
            ids.add(cue_list.id)
        for cue in self.walk():
            if cue.id in ids:
                self._add(found, f"duplicate id {cue.id!r}", cue, "id")
            ids.add(cue.id)
            if cue.number:
                if cue.number in numbers:
                    self._add(
                        found,
                        f"cue number {cue.number!r} is used twice (ids {numbers[cue.number]!r} and {cue.id!r})",
                        cue,
                        "number",
                    )
                else:
                    numbers[cue.number] = cue.id

    def _target_issues(self, found: list[Issue]) -> None:
        ids = {cl.id for cl in self.cue_lists} | {cue.id for cue in self.walk()}
        for cue in self.walk():
            target = getattr(cue, "target", None)
            if target is None:
                continue
            if target == cue.id:
                self._add(found, f"{cue.label()} targets itself", cue, "target")
            elif target not in ids:
                self._add(found, f"{cue.label()} targets unknown id {target!r}", cue, "target")

    def _trigger_issues(self, found: list[Issue]) -> None:
        cue_ids = {cue.id for cue in self.walk()}
        for cue_list in self.cue_lists:
            for cue in cue_list.walk():
                for trigger in cue.triggers:
                    if isinstance(trigger, CueTrigger):
                        if trigger.cue == cue.id:
                            self._add(found, f"{cue.label()} has a cue trigger on itself", cue, "triggers")
                        elif trigger.cue not in cue_ids:
                            self._add(
                                found, f"{cue.label()} has a cue trigger on unknown cue {trigger.cue!r}",
                                cue, "triggers",
                            )
                    elif isinstance(trigger, TimecodeTrigger):
                        settings = cue_list.timecode
                        if settings is None:
                            self._add(
                                found,
                                f"{cue.label()} has a timecode trigger, but its cue list "
                                f"{cue_list.name or cue_list.id!r} has no timecode settings",
                                cue, "triggers",
                            )
                        elif timecode_frames(trigger.time) >= settings.frames_per_second:
                            self._add(
                                found,
                                f"{cue.label()}: timecode {trigger.time} has more frames than "
                                f"{settings.fps:g} fps allows",
                                cue, "triggers",
                            )

    def _media_issues(self, found: list[Issue]) -> None:
        """Folder sources must name a known folder; cues share a file only if they agree on its source."""
        first: dict[str, MediaCue] = {}
        for cue in self.media_cues():
            if isinstance(cue.source, FolderFile) and cue.source.folder not in self.media_folders:
                self._add(
                    found, f"{cue.label()}'s source names unknown media folder {cue.source.folder!r}",
                    cue, "source",
                )
            path = self.media_path(cue)
            other = first.setdefault(path, cue)
            if other is cue:
                continue
            if other.source != cue.source:
                self._add(
                    found,
                    f"{other.label()} and {cue.label()} both use {path!r} but "
                    f"from different sources; give one of them its own 'file'",
                    cue, "file",
                )
            elif cue.sha256 and other.sha256 and cue.sha256 != other.sha256:
                self._add(found, f"{other.label()} and {cue.label()} give {path!r} different sha256s", cue, "sha256")

    def _fade_issues(self, found: list[Issue], cue: FadeCue) -> None:
        target = self.find(cue.target)
        if target is None or isinstance(target, GroupCue):
            return
        if not isinstance(target, (PlaybackCue, VisualCue)):
            self._add(found, f"{cue.label()} can only fade an audio, video, image or group cue", cue, "target")
            return
        if (cue.fades_sound or cue.rate is not None) and not isinstance(target, PlaybackCue):
            self._add(found, f"{cue.label()} fades sound or rate, but its target has no sound", cue, "target")
        if cue.fades_picture and not isinstance(target, VisualCue):
            self._add(found, f"{cue.label()} fades the picture, but its target has none", cue, "target")

    def _audio_issues(self, found: list[Issue]) -> None:
        for cue in self.walk():
            if isinstance(cue, FadeCue):
                self._fade_issues(found, cue)
            if not isinstance(cue, (PlaybackCue, FadeCue)):
                continue
            for output_id, send in cue.outputs.items():
                output = self.audio.output(output_id)
                if output is None:
                    self._add(found, f"{cue.label()} sends to unknown audio output {output_id!r}", cue, "outputs")
                    continue
                for channel, sources in (send.matrix or {}).items():
                    if channel not in output.channels:
                        self._add(
                            found, f"{cue.label()}: audio output {output_id!r} has no channel {channel!r}",
                            cue, "outputs",
                        )
                    file_channels = getattr(cue, "file_channels", None)
                    if file_channels and any(src > file_channels for src in sources):
                        self._add(
                            found,
                            f"{cue.label()}: routes a file channel above {file_channels}, the file's channel count",
                            cue, "outputs",
                        )

    def _video_issues(self, found: list[Issue]) -> None:
        for cue in self.walk():
            if isinstance(cue, VisualCue) and cue.stage is not None and self.video.stage(cue.stage) is None:
                self._add(found, f"{cue.label()} plays on unknown stage {cue.stage!r}", cue, "stage")

    def _light_issues(self, found: list[Issue]) -> None:
        for cue in self.walk():
            if not isinstance(cue, LightCue):
                continue
            for target in cue.levels:
                if self.rig.fixture(target) is None and self.rig.group(target) is None:
                    self._add(found, f"{cue.label()} sets levels on unknown fixture or group {target!r}", cue, "levels")

    def _light_warnings(self) -> list[Issue]:
        from cute.lighting import unsupported  # cute.lighting imports the model

        warnings: list[Issue] = []
        for cue in self.walk():
            if isinstance(cue, LightCue):
                for target, attribute in unsupported(self.rig, cue):
                    warnings.append(
                        Issue(f"{cue.label()} sets {attribute} on {target!r}, which has no {attribute}", cue.id, "levels")
                    )
        return warnings

    def _script_warnings(self) -> list[Issue]:
        """Ids a script names in a ``show`` call that aren't there (they'd be errors when it runs)."""
        lists = {cl.id for cl in self.cue_lists}
        cues = {cue.id: cue for cue in self.walk()}
        groups = {id for id, cue in cues.items() if isinstance(cue, GroupCue)}
        list_of = {cue.id: cl.id for cl in self.cue_lists for cue in cl.walk()}
        wants = {  # function -> (what it takes, the ids that fit)
            "go": ("cue list", lists),
            "start": ("cue or cue list", lists | cues.keys()),
            "stop": ("cue or cue list", lists | cues.keys()),
            "pause": ("cue or cue list", lists | cues.keys()),
            "resume": ("cue or cue list", lists | cues.keys()),
            "state": ("cue", cues.keys()),
            "cues": ("group or cue list", lists | groups),
        }
        warnings: list[Issue] = []
        for cue in self.walk():
            if not isinstance(cue, ScriptCue):
                continue
            for fn, args in cue.show_calls():
                if fn == "standby":
                    checks = [("cue list", lists), ("cue", cues.keys())]
                elif fn in wants:
                    checks = [wants[fn]]
                else:
                    continue
                for id, (what, fits) in zip(args, checks):
                    if id not in fits:
                        warnings.append(
                            Issue(f"{cue.label()}: show.{fn} names {id!r}, which is no {what}", cue.id, "code")
                        )
                if fn == "standby" and len(args) == 2 and args[0] in lists and args[1] in cues \
                        and list_of[args[1]] != args[0]:
                    warnings.append(
                        Issue(f"{cue.label()}: show.standby puts {args[1]!r} on a list it isn't in", cue.id, "code")
                    )
        return warnings

    def _trigger_loops(self) -> list[Issue]:
        """Cycles of cues starting each other through continue modes and cue triggers."""
        starts: dict[str, list[str]] = {}  # cue id -> ids of cues it starts
        for sequence in self.sequences():
            for cue, following in zip(sequence, sequence[1:]):
                if cue.continue_mode is not ContinueMode.NONE:
                    starts.setdefault(cue.id, []).append(following.id)
        for cue in self.walk():
            for trigger in cue.triggers:
                if isinstance(trigger, CueTrigger):
                    starts.setdefault(trigger.cue, []).append(cue.id)

        labels = {cue.id: cue.label() for cue in self.walk()}
        loops: list[Issue] = []
        seen: set[frozenset[str]] = set()
        state: dict[str, int] = {}  # 1 = on the current path, 2 = finished
        path: list[str] = []

        def visit(id: str) -> None:
            state[id] = 1
            path.append(id)
            for nxt in starts.get(id, []):
                if state.get(nxt) == 1:
                    cycle = path[path.index(nxt):]
                    if frozenset(cycle) not in seen:
                        seen.add(frozenset(cycle))
                        chain = " -> ".join(labels.get(i, repr(i)) for i in [*cycle, nxt])
                        loops.append(Issue(f"these cues start each other in a loop: {chain}", nxt))
                elif nxt not in state:
                    visit(nxt)
            path.pop()
            state[id] = 2

        for id in list(starts):
            if id not in state:
                visit(id)
        return loops

    @model_validator(mode="after")
    def check_references(self, info: ValidationInfo) -> Show:
        if info.context and info.context.get(DEFER_CHECKS):
            return self
        if problems := self.problems():
            raise ValueError("; ".join(problems))
        return self
