"""The web app's API, for ``cute serve``.

Stateless: the browser sends the show with each request, and nothing is
stored. Shows live in the user's own files or Google Drive, and the browser
talks to Drive directly, so this server never sees media or Google tokens.
The work itself is in ``service.py``, which the hosted static app runs in
the browser instead.

Configuration (environment variables), for Google Drive in the browser:

- ``CUTE_GOOGLE_CLIENT_ID``: an OAuth client ID of type "Web application".
- ``CUTE_GOOGLE_API_KEY``: an API key, for Google's file picker.
- ``CUTE_GOOGLE_APP_ID``: the Google Cloud project number, for the picker.

Without them, the app still works with local files.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from cute.web import service
from cute.web.service import CheckResult, ExportResult, Format, FormatResult, QlcExportResult, RelativeTo

STATIC_DIR = Path(__file__).parent / "static"


class ShowRequest(BaseModel):
    show: dict[str, Any]


class TextRequest(BaseModel):
    text: str
    format: Format = "yaml"


class FormatRequest(ShowRequest):
    format: Format = "yaml"


class ExportRequest(ShowRequest):
    media_root: str | None = None
    relative_to: RelativeTo = "show"


class Config(BaseModel):
    google: dict[str, str] | None = None


def _config() -> Config:
    client_id = os.environ.get("CUTE_GOOGLE_CLIENT_ID")
    if not client_id:
        return Config()
    return Config(google={
        "client_id": client_id,
        "api_key": os.environ.get("CUTE_GOOGLE_API_KEY", ""),
        "app_id": os.environ.get("CUTE_GOOGLE_APP_ID", ""),
    })


def create_app(static_dir: Path | None = STATIC_DIR) -> FastAPI:
    app = FastAPI(title="cute", docs_url="/api/docs", openapi_url="/api/openapi.json")

    @app.get("/api/config")
    def config() -> Config:
        return _config()

    @app.get("/api/schema")
    def schema() -> dict[str, Any]:
        return service.schema()

    @app.post("/api/check")
    def check_show(request: ShowRequest) -> CheckResult:
        """Validate a show; report problems with the cue and field they're about."""
        return service.check(request.show)

    @app.post("/api/parse")
    def parse(request: TextRequest) -> CheckResult:
        """Read YAML or JSON text, e.g. a file the user opened."""
        return service.parse(request.text, request.format)

    @app.post("/api/format")
    def format_show(request: FormatRequest) -> FormatResult:
        """The show as file text. A show that doesn't validate yet is written as it is."""
        return service.format_show(request.show, request.format)

    @app.post("/api/export/qlab", response_model=None)
    def export_qlab(request: ExportRequest) -> ExportResult | JSONResponse:
        """An AppleScript that builds the show in QLab 5."""
        result = service.export_qlab(request.show, request.media_root, request.relative_to)
        if isinstance(result, CheckResult):
            return JSONResponse(status_code=422, content=result.model_dump())
        return result

    @app.post("/api/export/qlc", response_model=None)
    def export_qlc(request: ShowRequest) -> QlcExportResult | JSONResponse:
        """A QLC+ workspace and its fixture definitions, as a base64 zip."""
        result = service.export_qlc(request.show)
        if isinstance(result, CheckResult):
            return JSONResponse(status_code=422, content=result.model_dump())
        return result

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    return app


app = create_app()
