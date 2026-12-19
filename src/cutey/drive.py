"""A small Google Drive client: just what fetching media needs.

Talks to the Drive REST API (v3) directly. Signing in lives in
``cutey.google_auth``; this module only needs a function that returns an
access token.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

DRIVE_API = "https://www.googleapis.com/drive/v3"
FOLDER_MIME = "application/vnd.google-apps.folder"
GOOGLE_APPS_MIME = "application/vnd.google-apps."
USER_AGENT = "cutey/0.1"
TIMEOUT_SECONDS = 30
_FIELDS = "id,name,mimeType,sha256Checksum,md5Checksum"


class DriveError(Exception):
    """Something that stops a Drive file from being found or read."""


class NotSignedIn(DriveError):
    pass


@dataclass(frozen=True)
class DriveFileInfo:
    id: str
    name: str
    mime_type: str
    sha256: str | None = None
    md5: str | None = None

    @classmethod
    def from_api(cls, data: dict) -> DriveFileInfo:
        return cls(
            id=data["id"],
            name=data.get("name", ""),
            mime_type=data.get("mimeType", ""),
            sha256=data.get("sha256Checksum"),
            md5=data.get("md5Checksum"),
        )


Opener = Callable[[Request], BinaryIO]


def _open(request: Request) -> BinaryIO:
    return urlopen(request, timeout=TIMEOUT_SECONDS)


def _quote_q(value: str) -> str:
    """Escape a value for a Drive search query string literal."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


class DriveClient:
    def __init__(self, token: Callable[[], str], opener: Opener = _open, api: str = DRIVE_API) -> None:
        self._token = token
        self._opener = opener
        self._api = api.rstrip("/")

    def request(self, path: str, params: dict[str, str]) -> Request:
        url = f"{self._api}/{path}?{urlencode(params)}"
        return Request(url, headers={"Authorization": f"Bearer {self._token()}", "User-Agent": USER_AGENT})

    def _json(self, path: str, params: dict[str, str], what: str) -> dict:
        try:
            with self._opener(self.request(path, params)) as response:
                return json.load(response)
        except HTTPError as e:
            raise DriveError(_http_message(e, what)) from None
        except URLError as e:
            raise DriveError(f"can't reach Google Drive: {e.reason}") from None

    def file(self, file_id: str) -> DriveFileInfo:
        """A file's details, by id."""
        data = self._json(f"files/{quote(file_id)}", {"fields": _FIELDS}, f"Drive file {file_id}")
        return _downloadable(DriveFileInfo.from_api(data))

    def find(self, folder_id: str, path: str) -> DriveFileInfo:
        """The file at ``path`` ('name.wav' or 'sub/name.wav') inside a folder."""
        parts = path.split("/")
        parent = folder_id
        for i, part in enumerate(parts):
            last = i == len(parts) - 1
            query = f"'{_quote_q(parent)}' in parents and name = '{_quote_q(part)}' and trashed = false"
            data = self._json(
                "files",
                {"q": query, "fields": f"files({_FIELDS})", "pageSize": "10"},
                f"Drive folder {folder_id}",
            )
            found = [DriveFileInfo.from_api(f) for f in data.get("files", [])]
            if not last:
                found = [f for f in found if f.mime_type == FOLDER_MIME]
            where = "/".join(parts[: i + 1])
            if not found:
                raise DriveError(f"no {'file' if last else 'folder'} named {where!r} in that Drive folder")
            if len(found) > 1:
                raise DriveError(
                    f"{len(found)} items are named {where!r} in that Drive folder; "
                    "rename one, or refer to the file by its id"
                )
            parent = found[0].id
        return _downloadable(found[0])

    def download_request(self, file_id: str) -> Request:
        return self.request(f"files/{quote(file_id)}", {"alt": "media"})


def _downloadable(info: DriveFileInfo) -> DriveFileInfo:
    if info.mime_type == FOLDER_MIME:
        raise DriveError(f"{info.name!r} is a folder, not a file")
    if info.mime_type.startswith(GOOGLE_APPS_MIME):
        raise DriveError(f"{info.name!r} is a Google Docs-type file, not a media file")
    return info


def _http_message(e: HTTPError, what: str) -> str:
    if e.code == 404:
        return f"{what} wasn't found, or isn't shared with the signed-in Google account"
    if e.code == 401:
        return "Google sign-in has expired or was revoked; run: cutey drive login"
    if e.code == 403:
        return f"Google Drive refused access to {what} (HTTP 403 {e.reason})"
    return f"Google Drive error for {what}: HTTP {e.code} {e.reason}"
