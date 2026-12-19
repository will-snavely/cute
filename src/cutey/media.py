"""Media files: where they come from, and facts about them."""

from __future__ import annotations

import hashlib
import posixpath
import re
import shutil
import struct
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

URL_SCHEMES = ("http", "https")


def check_media_url(url: str) -> str:
    """Raise ValueError unless ``url`` is an http(s) URL with a host."""
    parts = urlsplit(url.strip())
    if parts.scheme.lower() not in URL_SCHEMES or not parts.netloc:
        raise ValueError(f"{url!r} is not an http or https URL")
    return url.strip()


def file_name_from_url(url: str) -> str:
    """The file name to store a download under: the last part of the URL's path.

    Characters that are awkward in file names become '_'. If the URL has no
    usable name (``https://host/``), one is made from a hash of the URL.
    """
    name = unquote(posixpath.basename(urlsplit(url).path)).strip()
    name = re.sub(r"[^\w .()-]", "_", name).strip(" .")
    if not name:
        name = "download-" + hashlib.sha1(url.encode()).hexdigest()[:8]
    return name


def probe_channels(path: str | Path) -> int | None:
    """The number of audio channels in a file, or None if it can't be read.

    Reads WAV (including RF64) and AIFF headers directly; other formats
    use ffprobe if it is installed.
    """
    path = Path(path)
    try:
        with path.open("rb") as f:
            head = f.read(12)
            if head[:4] in (b"RIFF", b"RF64") and head[8:12] == b"WAVE":
                return _find_chunk(f, b"fmt ", "<", lambda d: struct.unpack("<H", d[2:4])[0])
            if head[:4] == b"FORM" and head[8:12] in (b"AIFF", b"AIFC"):
                return _find_chunk(f, b"COMM", ">", lambda d: struct.unpack(">h", d[0:2])[0])
    except OSError:
        return None
    return _ffprobe_channels(path)


def _find_chunk(f, chunk_id: bytes, endian: str, read) -> int | None:
    while header := f.read(8):
        if len(header) < 8:
            return None
        cid, size = header[:4], struct.unpack(endian + "I", header[4:])[0]
        if cid == chunk_id:
            data = f.read(min(size, 64))
            return read(data) if len(data) >= 4 else None
        f.seek(size + (size & 1), 1)
    return None


def _ffprobe_channels(path: Path) -> int | None:
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        return None
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=channels", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout.strip()
        return int(out) if out else None
    except (subprocess.SubprocessError, ValueError, OSError):
        return None
