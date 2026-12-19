"""Downloading media from the source URLs cues give."""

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

from cutey.model import Show

USER_AGENT = "cutey/0.1"
TIMEOUT_SECONDS = 30
_CHUNK = 1 << 16


class FetchStatus(StrEnum):
    DOWNLOADED = "downloaded"
    PRESENT = "present"
    """Already there; no sha256 to check it against."""
    VERIFIED = "verified"
    """Already there, and matches its sha256."""
    MISMATCH = "mismatch"
    """Already there, but doesn't match its sha256. Left alone."""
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


Opener = Callable[[Request], BinaryIO]


def _open(request: Request) -> BinaryIO:
    return urlopen(request, timeout=TIMEOUT_SECONDS)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_media(show: Show, base_dir: str | Path, force: bool = False, opener: Opener = _open) -> list[FetchResult]:
    """Download every cue's media that has a source and isn't here yet.

    Files already present are checked against their sha256 if one is given,
    and left alone either way. With ``force``, everything with a source is
    downloaded again. Each file is fetched once, however many cues use it.
    """
    base_dir = Path(base_dir)
    results: list[FetchResult] = []
    done: set[str] = set()
    for cue in show.media_cues():
        if cue.source is None:
            continue
        path = show.media_path(cue)
        if path in done:
            continue
        done.add(path)
        dest = base_dir / path
        if dest.exists() and not force:
            results.append(_check_existing(path, dest, cue.source, cue.sha256))
        else:
            results.append(_download(path, dest, cue.source, cue.sha256, opener))
    return results


def _check_existing(path: str, dest: Path, source: str, expected: str | None) -> FetchResult:
    if expected is None:
        return FetchResult(path, source, FetchStatus.PRESENT)
    actual = file_sha256(dest)
    if actual == expected:
        return FetchResult(path, source, FetchStatus.VERIFIED, actual)
    return FetchResult(
        path, source, FetchStatus.MISMATCH, actual,
        "the local file doesn't match its sha256; left as is (use --force to download it again)",
    )


def _download(path: str, dest: Path, source: str, expected: str | None, opener: Opener) -> FetchResult:
    partial = dest.with_name(dest.name + ".part")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with opener(Request(source, headers={"User-Agent": USER_AGENT})) as response, partial.open("wb") as out:
            while chunk := response.read(_CHUNK):
                digest.update(chunk)
                out.write(chunk)
        actual = digest.hexdigest()
        if expected is not None and actual != expected:
            partial.unlink()
            return FetchResult(
                path, source, FetchStatus.FAILED, actual,
                f"the download doesn't match its sha256 (got {actual}); nothing was saved",
            )
        os.replace(partial, dest)
        return FetchResult(path, source, FetchStatus.DOWNLOADED, actual)
    except (URLError, OSError, ValueError) as e:
        partial.unlink(missing_ok=True)
        if isinstance(e, HTTPError):
            reason = f"HTTP {e.code} {e.reason}"
        else:
            reason = getattr(e, "reason", None) or e
        return FetchResult(path, source, FetchStatus.FAILED, message=f"download failed: {reason}")
