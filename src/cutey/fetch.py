"""Downloading media from the sources cues give: URLs and Google Drive."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import BinaryIO
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from cutey.drive import DriveClient, DriveError
from cutey.model import Show
from cutey.model.media import FolderFile, GoogleDriveFile, MediaSource, describe_source

USER_AGENT = "cutey/0.1"
TIMEOUT_SECONDS = 30
_CHUNK = 1 << 16


class FetchStatus(StrEnum):
    DOWNLOADED = "downloaded"
    PRESENT = "present"
    """Already there; nothing to check it against."""
    VERIFIED = "verified"
    """Already there, and matches its checksum."""
    MISMATCH = "mismatch"
    """Already there, but doesn't match its checksum. Left alone."""
    FAILED = "failed"


@dataclass
class FetchResult:
    path: str
    source: str
    status: FetchStatus
    sha256: str | None = None
    message: str = ""

    @property
    def ok(self) -> bool:
        return self.status not in (FetchStatus.MISMATCH, FetchStatus.FAILED)


@dataclass
class Remote:
    """A resolved source: how to download it, and its checksums if the source knows them."""

    request: Request
    sha256: str | None = None
    md5: str | None = None


Opener = Callable[[Request], BinaryIO]
DriveFactory = Callable[[], DriveClient]


def _open(request: Request) -> BinaryIO:
    return urlopen(request, timeout=TIMEOUT_SECONDS)


def _default_drive(opener: Opener) -> DriveClient:
    from cutey.google_auth import token_provider

    return DriveClient(token_provider(), opener)


def file_digests(path: Path) -> tuple[str, str]:
    """(sha256, md5) of a file."""
    sha256, md5 = hashlib.sha256(), hashlib.md5()
    with path.open("rb") as f:
        while chunk := f.read(_CHUNK):
            sha256.update(chunk)
            md5.update(chunk)
    return sha256.hexdigest(), md5.hexdigest()


def file_sha256(path: Path) -> str:
    return file_digests(path)[0]


def fetch_media(
    show: Show,
    base_dir: str | Path,
    force: bool = False,
    opener: Opener = _open,
    drive: DriveFactory | None = None,
) -> list[FetchResult]:
    """Download every cue's media that has a source and isn't here yet.

    Files already present are checked against the cue's sha256, or else the
    checksum Google Drive reports, and are left alone either way. With
    ``force``, everything with a source is downloaded again. Each file is
    fetched once, however many cues use it.

    ``drive`` makes the Drive client; by default it signs in with the token
    saved by ``cutey drive login``.
    """
    base_dir = Path(base_dir)
    make_drive = drive or (lambda: _default_drive(opener))
    client: DriveClient | None = None
    client_error: str | None = None

    def get_drive() -> DriveClient:
        nonlocal client, client_error
        if client_error is not None:
            raise DriveError(client_error)
        if client is None:
            try:
                client = make_drive()
            except DriveError as e:
                client_error = str(e)
                raise
        return client

    results: list[FetchResult] = []
    done: set[str] = set()
    for cue in show.media_cues():
        if cue.source is None:
            continue
        path = show.media_path(cue)
        if path in done:
            continue
        done.add(path)
        label = describe_source(cue.source)
        try:
            remote = _resolve(cue.source, show, get_drive)
        except DriveError as e:
            results.append(FetchResult(path, label, FetchStatus.FAILED, message=str(e)))
            continue
        results.append(_fetch_one(path, base_dir / path, label, cue.sha256, remote, force, opener))
    return results


def _resolve(source: MediaSource, show: Show, get_drive: Callable[[], DriveClient]) -> Remote:
    if isinstance(source, str):
        return Remote(Request(source, headers={"User-Agent": USER_AGENT}))
    drive = get_drive()
    if isinstance(source, GoogleDriveFile):
        info = drive.file(source.google_drive_file)
    else:
        assert isinstance(source, FolderFile)
        folder = show.media_folders[source.folder]
        info = drive.find(folder.google_drive_folder, source.name)
    return Remote(drive.download_request(info.id), info.sha256, info.md5)


def _fetch_one(
    path: str, dest: Path, label: str, pinned: str | None, remote: Remote, force: bool, opener: Opener
) -> FetchResult:
    if pinned and remote.sha256 and remote.sha256 != pinned:
        return FetchResult(
            path, label, FetchStatus.FAILED, remote.sha256,
            "the file at the source has changed since its sha256 was pinned; "
            "check it, then update the cue's sha256",
        )
    if dest.exists() and not force:
        return _check_existing(path, dest, label, pinned, remote)
    return _download(path, dest, label, pinned, remote, opener)


def _check_existing(path: str, dest: Path, label: str, pinned: str | None, remote: Remote) -> FetchResult:
    if not (pinned or remote.sha256 or remote.md5):
        return FetchResult(path, label, FetchStatus.PRESENT)
    sha256, md5 = file_digests(dest)
    if pinned:
        matches, against = sha256 == pinned, "its sha256"
    elif remote.sha256:
        matches, against = sha256 == remote.sha256, "the copy at the source (changed there or here)"
    else:
        matches, against = md5 == remote.md5, "the copy at the source (changed there or here)"
    if matches:
        return FetchResult(path, label, FetchStatus.VERIFIED, sha256)
    return FetchResult(
        path, label, FetchStatus.MISMATCH, sha256,
        f"the local file doesn't match {against}; left as is (use --force to download it again)",
    )


def _download(
    path: str, dest: Path, label: str, pinned: str | None, remote: Remote, opener: Opener
) -> FetchResult:
    partial = dest.with_name(dest.name + ".part")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        sha256, md5 = hashlib.sha256(), hashlib.md5()
        with opener(remote.request) as response, partial.open("wb") as out:
            while chunk := response.read(_CHUNK):
                sha256.update(chunk)
                md5.update(chunk)
                out.write(chunk)
        actual = sha256.hexdigest()
        problem = None
        if pinned is not None and actual != pinned:
            problem = f"the download doesn't match its sha256 (got {actual}); nothing was saved"
        elif (remote.sha256 and actual != remote.sha256) or (remote.md5 and md5.hexdigest() != remote.md5):
            problem = "the download doesn't match the source's checksum (corrupted?); nothing was saved"
        if problem:
            partial.unlink()
            return FetchResult(path, label, FetchStatus.FAILED, actual, problem)
        os.replace(partial, dest)
        return FetchResult(path, label, FetchStatus.DOWNLOADED, actual)
    except (URLError, OSError, ValueError) as e:
        partial.unlink(missing_ok=True)
        if isinstance(e, HTTPError):
            reason = f"HTTP {e.code} {e.reason}"
        else:
            reason = getattr(e, "reason", None) or e
        return FetchResult(path, label, FetchStatus.FAILED, message=f"download failed: {reason}")
