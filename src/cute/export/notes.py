"""Notes exporters give about what they couldn't carry over."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ExportNote:
    """Something the export couldn't carry over, and the cue it's about, if any."""

    message: str
    cue_id: str | None = None
    cue: str | None = None
    """The cue, named for messages: 'cue 12 "Rain"'."""

    def __str__(self) -> str:
        return f"{self.cue}: {self.message}" if self.cue else self.message
