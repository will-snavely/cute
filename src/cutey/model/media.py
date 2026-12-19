"""Fields shared by cues that play a media file (audio now; video later)."""

from __future__ import annotations

import posixpath
from typing import Annotated, Any

from pydantic import AfterValidator, BeforeValidator, Field, model_validator

from cutey.media import check_media_url, file_name_from_url
from cutey.model.base import CueBase
from cutey.units import Duration

DEFAULT_MEDIA_DIR = "media"


def _lower(value: Any) -> Any:
    return value.strip().lower() if isinstance(value, str) else value


MediaUrl = Annotated[str, AfterValidator(check_media_url)]
Sha256 = Annotated[str, BeforeValidator(_lower), Field(pattern=r"^[0-9a-f]{64}$")]


class MediaCue(CueBase):
    """A cue that plays a file.

    Give ``file`` (a path relative to the show file), ``source`` (a URL to
    download it from), or both. With only ``source``, the file is stored in
    the show's ``media_dir`` under the name at the end of the URL.
    """

    file: Annotated[str, Field(min_length=1)] | None = Field(
        None,
        description="Path relative to the show file. With only a source, "
        "defaults to <media_dir>/<file name from the URL>.",
    )
    source: MediaUrl | None = Field(None, description="An http(s) URL to download the file from.")
    sha256: Sha256 | None = Field(
        None, description="The file's SHA-256, to check downloads and local copies against."
    )
    fade_in: Duration = Field(0.0, description="Fade up from silence (and black, for visuals).")
    fade_out: Duration = Field(0.0, description="Fade down at the end.")

    @model_validator(mode="after")
    def check_file_or_source(self) -> MediaCue:
        if self.file is None and self.source is None:
            raise ValueError("give a file, a source URL, or both")
        return self

    def local_file(self, media_dir: str = DEFAULT_MEDIA_DIR) -> str:
        """Where the file is (or will be, once fetched), relative to the show file."""
        if self.file is not None:
            return self.file
        assert self.source is not None
        return posixpath.join(media_dir, file_name_from_url(self.source))
