"""Point a validation error at the cue it's about, by its number and name.

Pydantic reports where an error is as a path through the model, with union
tags mixed in (``cue_lists.0.cues.1.audio.level``). Walking the data the
user wrote alongside it gives the path in their file, the cue it's in and a
name for that cue they'll recognize: 'cue 12 "Rain"'.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from cute.model.base import cue_label


@dataclass(frozen=True)
class Location:
    path: list[str | int]
    """Where in the data the problem is."""
    cue_id: str | None = None
    field: str | None = None
    """The cue's field it's in, if it's in a cue."""
    cue: str | None = None
    """The cue, named for a message ('cue 12 "Rain"'), if it's in a cue."""


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _name(cue: dict[str, Any], where: str) -> str:
    return cue_label(cue.get("number"), cue.get("name"), cue.get("type"), cue.get("id"), where=where)


def locate(loc: tuple[Any, ...] | list[Any], data: Any) -> Location:
    """Turn a pydantic error location into a path in ``data``, plus the cue and field it's in."""
    path: list[str | int] = []
    cur: Any = data
    cue: dict[str, Any] | None = None
    cue_name: str | None = None
    container: str | None = None  # "list 'Main'" or a group's name, for cues without number or name
    field: str | None = None
    parent_key: str | int | None = None
    for seg in loc:
        if isinstance(seg, int) and isinstance(cur, list) and 0 <= seg < len(cur):
            path.append(seg)
            cur = cur[seg]
            if parent_key == "cue_lists" and isinstance(cur, dict):
                list_name = cur.get("name") or cur.get("id")
                container = f"list {list_name!r}" if list_name else f"list {seg + 1}"
            elif parent_key == "cues" and isinstance(cur, dict):
                if cue is not None:
                    container = cue_name  # a cue inside a group
                cue, field = cur, None
                cue_name = _name(cur, f"{_ordinal(seg + 1)} in {container or 'its list'}")
        elif isinstance(seg, str) and isinstance(cur, dict):
            if seg in cur:
                path.append(seg)
                if cue is not None and field is None and seg != "cues":
                    field = seg
                cur = cur[seg]
            elif seg == cur.get("type") or seg.startswith("function-"):
                continue  # a union tag
            else:
                path.append(seg)  # a missing field
                if cue is not None and field is None:
                    field = seg
                cur = None
        else:
            continue  # inside a scalar: union member names
        parent_key = seg
    cue_id = cue.get("id") if cue is not None else None
    return Location(path, cue_id if isinstance(cue_id, str) else None, field, cue_name)


def clean_message(msg: str) -> str:
    return re.sub(r"^Value error, ", "", msg)


def format_path(path: list[str | int]) -> str:
    out = ""
    for part in path:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out or "(show)"


def describe(error: dict[str, Any], data: Any) -> str:
    """One pydantic error as a line for people: 'cue 12 "Rain": level: cannot read ...'."""
    where = locate(error["loc"], data)
    message = clean_message(error["msg"])
    if where.cue:
        return f"{where.cue}: {where.field}: {message}" if where.field else f"{where.cue}: {message}"
    return f"{format_path(where.path)}: {message}"
