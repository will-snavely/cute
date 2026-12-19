"""Media files: where cues' files come from, and fields shared by media cues.

A media cue's ``source`` says where to download its file from:

- a URL: ``source: https://example.com/sfx/thunder.wav``
- a Google Drive file, by id: ``source: {google_drive_file: 1AbC..., name: thunder.wav}``
- a file in one of the show's ``media_folders``, by name:
  ``source: {folder: show, name: sfx/thunder.wav}``

Playback is always from a local copy (``cutey media fetch`` makes it).
"""

from __future__ import annotations

import posixpath
from typing import Annotated, Any

from pydantic import AfterValidator, BeforeValidator, Discriminator, Field, Tag, model_validator

from cutey.media import check_media_url, file_name_from_url
from cutey.model.base import CueBase
from cutey.model.base_model import CuteyModel
from cutey.units import Duration

DEFAULT_MEDIA_DIR = "media"


def _lower(value: Any) -> Any:
    return value.strip().lower() if isinstance(value, str) else value


def _check_relative_path(value: str) -> str:
    normal = posixpath.normpath(value)
    if value.startswith("/") or normal == "." or normal.startswith(".."):
        raise ValueError(f"{value!r} must be a relative path inside the folder")
    return value


MediaUrl = Annotated[str, AfterValidator(check_media_url)]
Sha256 = Annotated[str, BeforeValidator(_lower), Field(pattern=r"^[0-9a-f]{64}$")]
DriveId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{10,}$")]
FolderName = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$")]
RelativePath = Annotated[str, Field(min_length=1), AfterValidator(_check_relative_path)]


# --- Sources -----------------------------------------------------------------


class GoogleDriveFile(CuteyModel):
    """A file in Google Drive, by its id."""

    google_drive_file: DriveId
    name: RelativePath | None = Field(
        None, description="The name to store it under locally. Needed unless the cue gives 'file'."
    )


class FolderFile(CuteyModel):
    """A file found by name in one of the show's media_folders."""

    folder: FolderName = Field(description="A key of the show's media_folders.")
    name: RelativePath = Field(description="The file's name in that folder; 'sub/name.wav' for a subfolder.")


class GoogleDriveFolder(CuteyModel):
    """A folder in Google Drive, by its id."""

    google_drive_folder: DriveId


def _source_kind(value: Any) -> str | None:
    """Which kind of source a value is, so errors come from that kind only."""
    if isinstance(value, (str, GoogleDriveFile, FolderFile)):
        return {str: "url", GoogleDriveFile: "google_drive_file", FolderFile: "folder"}[
            str if isinstance(value, str) else type(value)
        ]
    if isinstance(value, dict):
        if "google_drive_file" in value:
            return "google_drive_file"
        if "folder" in value:
            return "folder"
    return None


MediaSource = Annotated[
    Annotated[MediaUrl, Tag("url")]
    | Annotated[GoogleDriveFile, Tag("google_drive_file")]
    | Annotated[FolderFile, Tag("folder")],
    Discriminator(
        _source_kind,
        custom_error_type="invalid_source",
        custom_error_message="a source is an http(s) URL, {google_drive_file: <id>, name: <name>}, "
        "or {folder: <media folder>, name: <name>}",
    ),
]


def describe_source(source: MediaSource) -> str:
    """A short description for messages."""
    if isinstance(source, str):
        return source
    if isinstance(source, GoogleDriveFile):
        return f"Google Drive file {source.google_drive_file}"
    return f"{source.name!r} in media folder {source.folder!r}"


# --- Media cues --------------------------------------------------------------


class MediaCue(CueBase):
    """A cue that plays a file.

    Give ``file`` (a path relative to the show file), ``source`` (where to
    download it from), or both. With only ``source``, the file is stored in
    the show's ``media_dir``: under the URL's last part, the Drive file's
    ``name``, or the folder file's ``name``.
    """

    file: Annotated[str, Field(min_length=1)] | None = Field(
        None,
        description="Path relative to the show file. With only a source, "
        "defaults to <media_dir>/<name from the source>.",
    )
    source: MediaSource | None = Field(
        None,
        description="Where to download the file from: an http(s) URL, "
        "{google_drive_file: id, name: ...}, or {folder: <media folder>, name: ...}.",
    )
    sha256: Sha256 | None = Field(
        None, description="The file's SHA-256, to check downloads and local copies against."
    )
    fade_in: Duration = Field(0.0, description="Fade up from silence (and black, for visuals).")
    fade_out: Duration = Field(0.0, description="Fade down at the end.")

    @model_validator(mode="after")
    def check_file_or_source(self) -> MediaCue:
        if self.file is None and self.source is None:
            raise ValueError("give a file, a source, or both")
        if self.file is None and isinstance(self.source, GoogleDriveFile) and self.source.name is None:
            raise ValueError("a google_drive_file source needs a name to store it under (or give the cue a file)")
        return self

    def local_file(self, media_dir: str = DEFAULT_MEDIA_DIR) -> str:
        """Where the file is (or will be, once fetched), relative to the show file."""
        if self.file is not None:
            return self.file
        source = self.source
        if isinstance(source, str):
            name = file_name_from_url(source)
        else:
            assert source is not None and source.name is not None
            name = source.name
        return posixpath.join(media_dir, name)
