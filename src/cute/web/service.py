"""What the web app asks of the library: check, parse, format and export a show.

Plain functions over JSON-like data, with no web framework, so the same
code serves ``cute serve`` (through FastAPI, in ``app.py``) and the hosted
static app, where it runs in the browser on Pyodide (``call``).
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ValidationError

from cute import io
from cute.export.qlab import to_applescript
from cute.model import Show
from cute.model.show import DEFER_CHECKS, Issue

Format = Literal["yaml", "json"]
RelativeTo = Literal["show", "media"]


class ApiIssue(BaseModel):
    message: str
    path: list[str | int] = []
    """Where in the show data the problem is, when known."""
    cue_id: str | None = None
    field: str | None = None


class CheckResult(BaseModel):
    ok: bool
    show: dict[str, Any] | None = None
    """The show as the library reads it (ids filled in, defaults left out); None if it can't be read."""
    errors: list[ApiIssue] = []
    warnings: list[ApiIssue] = []
    data: dict[str, Any] | None = None
    """From parse: the file's data as written, so a show with errors can still be opened and fixed."""


class FormatResult(BaseModel):
    text: str
    valid: bool


class ExportResult(BaseModel):
    script: str
    filename: str
    setup_sheet: list[str]
    warnings: list[str]


# --- Checking ----------------------------------------------------------------


def _locate(loc: tuple[Any, ...], data: Any) -> tuple[list[str | int], str | None, str | None]:
    """Turn a pydantic error location into a path in the data, plus the cue and field it's in.

    Pydantic locations include union tags ('audio', 'function-after[...]',
    'url', ...) that aren't keys in the data; they're dropped by walking the
    data alongside.
    """
    path: list[str | int] = []
    cur: Any = data
    cue_id = field = None
    parent_key: str | int | None = None
    for seg in loc:
        if isinstance(seg, int) and isinstance(cur, list) and 0 <= seg < len(cur):
            path.append(seg)
            cur = cur[seg]
            if parent_key == "cues" and isinstance(cur, dict):
                cue_id, field = cur.get("id"), None
        elif isinstance(seg, str) and isinstance(cur, dict):
            if seg in cur:
                path.append(seg)
                if cue_id is not None and field is None and parent_key != "cues":
                    field = seg
                cur = cur[seg]
            elif seg == cur.get("type") or seg.startswith("function-"):
                continue  # a union tag
            else:
                path.append(seg)  # a missing field
                if cue_id is not None and field is None:
                    field = seg
                cur = None
        else:
            continue  # inside a scalar: union member names
        parent_key = seg
    if cue_id is not None and field is None and path and path[-1] != "cues":
        last = path[-1]
        field = last if isinstance(last, str) else None
    return path, cue_id if isinstance(cue_id, str) else None, field


def _from_pydantic(error: dict[str, Any], data: Any) -> ApiIssue:
    path, cue_id, field = _locate(tuple(error["loc"]), data)
    message = re.sub(r"^Value error, ", "", error["msg"])
    return ApiIssue(message=message, path=path, cue_id=cue_id, field=field)


def _from_issue(issue: Issue) -> ApiIssue:
    return ApiIssue(message=issue.message, cue_id=issue.cue_id, field=issue.field)


def read_show(data: Any) -> tuple[Show | None, CheckResult]:
    """The show, if it can be read at all, and its problems tied to cues and fields."""
    try:
        show = Show.model_validate(data, context={DEFER_CHECKS: True})
    except ValidationError as e:
        return None, CheckResult(ok=False, errors=[_from_pydantic(err, data) for err in e.errors()])
    errors = [_from_issue(i) for i in show.issues()]
    warnings = [_from_issue(i) for i in show.warning_issues()]
    return show, CheckResult(ok=not errors, show=io.to_data(show), errors=errors, warnings=warnings)


def _safe_filename(title: str, suffix: str) -> str:
    stem = re.sub(r"[^\w .-]", "", title).strip() or "show"
    return f"{stem}{suffix}"


# --- Operations --------------------------------------------------------------


def schema() -> dict[str, Any]:
    return io.json_schema()


def check(show: dict[str, Any]) -> CheckResult:
    """Validate a show; report problems with the cue and field they're about."""
    return read_show(show)[1]


def parse(text: str, format: Format = "yaml") -> CheckResult:
    """Read YAML or JSON text, e.g. a file the user opened."""
    try:
        data = io.parse(text, format)
    except (yaml.YAMLError, ValueError) as e:
        return CheckResult(ok=False, errors=[ApiIssue(message=f"can't read the file: {e}")])
    if not isinstance(data, dict):
        return CheckResult(ok=False, errors=[ApiIssue(message="the file doesn't contain a show")])
    result = check(data)
    result.data = data
    return result


def format_show(show: dict[str, Any], format: Format = "yaml") -> FormatResult:
    """The show as file text. A show that doesn't validate yet is written as it is."""
    model, _ = read_show(show)
    if model is None:
        return FormatResult(text=io.dump_data(show, format), valid=False)
    return FormatResult(text=io.dumps(model, format), valid=not model.issues())


def export_qlab(
    show: dict[str, Any], media_root: str | None = None, relative_to: RelativeTo = "show"
) -> ExportResult | CheckResult:
    """An AppleScript that builds the show in QLab 5, or the show's problems if it has any."""
    model, result = read_show(show)
    if model is None or not result.ok:
        return result
    script, plan = to_applescript(model, None, media_root, relative_to)
    return ExportResult(
        script=script,
        filename=_safe_filename(model.title, ".applescript"),
        setup_sheet=plan.setup_sheet(),
        warnings=plan.warnings,
    )


OPERATIONS = {
    "schema": schema,
    "check": check,
    "parse": parse,
    "format": format_show,
    "export_qlab": export_qlab,
}


def call(name: str, args_json: str) -> str:
    """Run an operation from JSON arguments, returning JSON: the browser's way in."""
    result = OPERATIONS[name](**json.loads(args_json))
    if isinstance(result, BaseModel):
        return result.model_dump_json()
    return json.dumps(result)
