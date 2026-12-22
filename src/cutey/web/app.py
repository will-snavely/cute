"""The web app's API.

Stateless: the browser sends the show with each request, and nothing is
stored. Shows live in the user's own files or Google Drive, and the browser
talks to Drive directly, so this server never sees media or Google tokens.

Configuration (environment variables), for Google Drive in the browser:

- ``CUTEY_GOOGLE_CLIENT_ID``: an OAuth client ID of type "Web application".
- ``CUTEY_GOOGLE_API_KEY``: an API key, for Google's file picker.
- ``CUTEY_GOOGLE_APP_ID``: the Google Cloud project number, for the picker.

Without them, the app still works with local files.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from cutey import io
from cutey.export.qlab import to_applescript
from cutey.model import Show
from cutey.model.show import DEFER_CHECKS, Issue

STATIC_DIR = Path(__file__).parent / "static"

Format = Literal["yaml", "json"]


# --- Requests and responses --------------------------------------------------


class ShowRequest(BaseModel):
    show: dict[str, Any]


class TextRequest(BaseModel):
    text: str
    format: Format = "yaml"


class FormatRequest(ShowRequest):
    format: Format = "yaml"


class ExportRequest(ShowRequest):
    media_root: str | None = None
    relative_to: Literal["show", "media"] = "show"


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
    """From /api/parse: the file's data as written, so a show with errors can still be opened and fixed."""


class FormatResult(BaseModel):
    text: str
    valid: bool


class ExportResult(BaseModel):
    script: str
    filename: str
    setup_sheet: list[str]
    warnings: list[str]


class Config(BaseModel):
    google: dict[str, str] | None = None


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


def check(data: Any) -> tuple[Show | None, CheckResult]:
    try:
        show = Show.model_validate(data, context={DEFER_CHECKS: True})
    except ValidationError as e:
        return None, CheckResult(ok=False, errors=[_from_pydantic(err, data) for err in e.errors()])
    errors = [_from_issue(i) for i in show.issues()]
    warnings = [_from_issue(i) for i in show.warning_issues()]
    return show, CheckResult(ok=not errors, show=io.to_data(show), errors=errors, warnings=warnings)


# --- The app -----------------------------------------------------------------


def _config() -> Config:
    client_id = os.environ.get("CUTEY_GOOGLE_CLIENT_ID")
    if not client_id:
        return Config()
    return Config(google={
        "client_id": client_id,
        "api_key": os.environ.get("CUTEY_GOOGLE_API_KEY", ""),
        "app_id": os.environ.get("CUTEY_GOOGLE_APP_ID", ""),
    })


def _safe_filename(title: str, suffix: str) -> str:
    stem = re.sub(r"[^\w .-]", "", title).strip() or "show"
    return f"{stem}{suffix}"


def create_app(static_dir: Path | None = STATIC_DIR) -> FastAPI:
    app = FastAPI(title="cutey", docs_url="/api/docs", openapi_url="/api/openapi.json")

    @app.get("/api/config")
    def config() -> Config:
        return _config()

    @app.get("/api/schema")
    def schema() -> dict[str, Any]:
        return io.json_schema()

    @app.post("/api/check")
    def check_show(request: ShowRequest) -> CheckResult:
        """Validate a show; report problems with the cue and field they're about."""
        return check(request.show)[1]

    @app.post("/api/parse")
    def parse(request: TextRequest) -> CheckResult:
        """Read YAML or JSON text, e.g. a file the user opened."""
        try:
            data = io.parse(request.text, request.format)
        except (yaml.YAMLError, ValueError) as e:
            return CheckResult(ok=False, errors=[ApiIssue(message=f"can't read the file: {e}")])
        if not isinstance(data, dict):
            return CheckResult(ok=False, errors=[ApiIssue(message="the file doesn't contain a show")])
        result = check(data)[1]
        result.data = data
        return result

    @app.post("/api/format")
    def format_show(request: FormatRequest) -> FormatResult:
        """The show as file text. A show that doesn't validate yet is written as it is."""
        show, _ = check(request.show)
        if show is None:
            return FormatResult(text=io.dump_data(request.show, request.format), valid=False)
        return FormatResult(text=io.dumps(show, request.format), valid=not show.issues())

    @app.post("/api/export/qlab", response_model=None)
    def export_qlab(request: ExportRequest) -> ExportResult | JSONResponse:
        """An AppleScript that builds the show in QLab 5."""
        show, result = check(request.show)
        if show is None or not result.ok:
            return JSONResponse(status_code=422, content=result.model_dump())
        script, plan = to_applescript(show, None, request.media_root, request.relative_to)
        return ExportResult(
            script=script,
            filename=_safe_filename(show.title, ".applescript"),
            setup_sheet=plan.setup_sheet(),
            warnings=plan.warnings,
        )

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    return app


app = create_app()
