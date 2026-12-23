"""What the web app asks of the library: check, parse, format and export a show.

Plain functions over JSON-like data, with no web framework, so the same
code serves ``cute serve`` (through FastAPI, in ``app.py``) and the hosted
static app, where it runs in the browser on Pyodide (``call``).
"""

from __future__ import annotations

import base64
import json
import re
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ValidationError

from cute import io
from cute.export.qlab import to_applescript
from cute.export.qlc import file_stem, to_qlc
from cute.locate import clean_message, locate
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
    cue: str | None = None
    """The cue it's about, named by what it has: 'cue 12 "Rain"', 'audio cue "Rain"'."""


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
    warnings: list[ApiIssue]
    """What the export couldn't carry over; each message without the cue's name, which is in ``cue``."""


class QlcExportResult(BaseModel):
    filename: str
    archive: str
    """The zip archive, base64-encoded."""
    files: list[str]
    """What's in the archive: the workspace, then its fixture definitions."""
    setup_sheet: list[str]
    warnings: list[ApiIssue]


# --- Checking ----------------------------------------------------------------


def _from_pydantic(error: dict[str, Any], data: Any) -> ApiIssue:
    where = locate(error["loc"], data)
    return ApiIssue(
        message=clean_message(error["msg"]), path=where.path, cue_id=where.cue_id, field=where.field, cue=where.cue
    )


def read_show(data: Any) -> tuple[Show | None, CheckResult]:
    """The show, if it can be read at all, and its problems tied to cues and fields."""
    try:
        show = Show.model_validate(data, context={DEFER_CHECKS: True})
    except ValidationError as e:
        return None, CheckResult(ok=False, errors=[_from_pydantic(err, data) for err in e.errors()])
    labels = {cue.id: cue.label() for cue in show.walk()}

    def api(issue: Issue) -> ApiIssue:
        cue = labels.get(issue.cue_id) if issue.cue_id else None
        return ApiIssue(message=issue.message, cue_id=issue.cue_id, field=issue.field, cue=cue)

    errors = [api(i) for i in show.issues()]
    warnings = [api(i) for i in show.warning_issues()]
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
        warnings=[ApiIssue(message=note.message, cue_id=note.cue_id, cue=note.cue) for note in plan.notes],
    )


def export_qlc(show: dict[str, Any]) -> QlcExportResult | CheckResult:
    """A QLC+ workspace and its fixture definitions, zipped; or the show's problems if it has any.

    Media paths are as the show gives them, so the files belong in the show folder.
    """
    model, result = read_show(show)
    if model is None or not result.ok:
        return result
    stem = file_stem(model.title)
    export = to_qlc(model, stem)
    return QlcExportResult(
        filename=f"{stem} (QLC+).zip",
        archive=base64.b64encode(export.zip()).decode("ascii"),
        files=[f.name for f in export.files],
        setup_sheet=export.setup_sheet,
        warnings=[ApiIssue(message=note.message, cue_id=note.cue_id, cue=note.cue) for note in export.notes],
    )


OPERATIONS = {
    "schema": schema,
    "check": check,
    "parse": parse,
    "format": format_show,
    "export_qlab": export_qlab,
    "export_qlc": export_qlc,
}


def call(name: str, args_json: str) -> str:
    """Run an operation from JSON arguments, returning JSON: the browser's way in."""
    result = OPERATIONS[name](**json.loads(args_json))
    if isinstance(result, BaseModel):
        return result.model_dump_json()
    return json.dumps(result)
