"""Export to QLab 5."""

from __future__ import annotations

from pathlib import Path

from cutey.export.qlab import applescript
from cutey.export.qlab.plan import QLabPlan, build_plan
from cutey.model import Show

__all__ = ["QLabPlan", "build_plan", "to_applescript"]


def to_applescript(
    show: Show, base_dir: str | Path | None = None, media_root: str | None = None
) -> tuple[str, QLabPlan]:
    """An AppleScript that builds ``show`` in QLab 5, and the plan behind it.

    ``base_dir``: the show file's folder here, for reading media files.
    ``media_root``: the show folder's path on the Mac; asked for if omitted.
    """
    plan = build_plan(show, base_dir)
    return applescript.render(plan, media_root), plan
