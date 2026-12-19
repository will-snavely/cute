"""Export to QLab 5."""

from __future__ import annotations

from pathlib import Path

from cutey.export.qlab import applescript
from cutey.export.qlab.applescript import RelativeTo
from cutey.export.qlab.plan import QLabPlan, build_plan
from cutey.model import Show

__all__ = ["QLabPlan", "RelativeTo", "build_plan", "to_applescript"]


def to_applescript(
    show: Show,
    base_dir: str | Path | None = None,
    media_root: str | None = None,
    relative_to: RelativeTo = "show",
) -> tuple[str, QLabPlan]:
    """An AppleScript that builds ``show`` in QLab 5, and the plan behind it.

    ``base_dir``: the show file's folder here, for reading media files.
    ``relative_to``: whether media paths start from the show folder (paths
    as the show gives them) or the media folder (paths inside the show's
    media_dir).
    ``media_root``: that folder's path on the Mac; the script asks for it
    if omitted.
    """
    plan = build_plan(show, base_dir)
    if relative_to == "media":
        plan = plan.relative_to_media_dir()
    return applescript.render(plan, media_root, relative_to), plan
