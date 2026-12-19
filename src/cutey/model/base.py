"""Base classes shared by every model object."""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any, ClassVar

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from cutey.units import CueId, CueNumber, Duration

EXTENSION_PREFIX = "x-"


def new_id() -> str:
    return str(uuid.uuid4())


def _extension_schema(schema: dict[str, Any]) -> None:
    schema["additionalProperties"] = False
    schema["patternProperties"] = {f"^{EXTENSION_PREFIX}": {}}


class CuteyModel(BaseModel):
    """Base for every model object.

    Unknown keys are rejected (so typos are caught), except vendor extensions
    whose names start with ``x-``, e.g. ``x-qlab``. Adapters use extensions to
    carry tool-specific data through a round trip untouched.
    """

    model_config = ConfigDict(
        extra="allow",
        validate_by_name=True,
        validate_by_alias=True,
        serialize_by_alias=True,
        coerce_numbers_to_str=True,
        json_schema_extra=_extension_schema,
    )

    # Fields written out even when they hold their default value, in this
    # order, at the top of the object.
    dump_first: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="after")
    def check_extension_keys(self) -> CuteyModel:
        unknown = [k for k in self.__pydantic_extra__ or {} if not k.startswith(EXTENSION_PREFIX)]
        if unknown:
            names = ", ".join(repr(k) for k in sorted(unknown))
            raise ValueError(
                f"unknown field(s) {names}; vendor-specific data must use an "
                f"'{EXTENSION_PREFIX}' prefix, e.g. 'x-qlab'"
            )
        return self

    @model_serializer(mode="wrap")
    def serialize_model(
        self, handler: SerializerFunctionWrapHandler, info: SerializationInfo
    ) -> Any:
        data = handler(self)
        if not self.dump_first or not isinstance(data, dict):
            return data
        head = {name: data.get(name, getattr(self, name)) for name in self.dump_first}
        return head | {k: v for k, v in data.items() if k not in head}

    @property
    def extensions(self) -> dict[str, Any]:
        """Vendor extension data, keyed by vendor name without the prefix."""
        return {
            k.removeprefix(EXTENSION_PREFIX): v
            for k, v in (self.__pydantic_extra__ or {}).items()
        }

    def extension(self, vendor: str) -> Any:
        return (self.__pydantic_extra__ or {}).get(EXTENSION_PREFIX + vendor)

    def set_extension(self, vendor: str, data: Any) -> None:
        if self.__pydantic_extra__ is None:
            self.__pydantic_extra__ = {}
        self.__pydantic_extra__[EXTENSION_PREFIX + vendor] = data


class ContinueMode(StrEnum):
    """What happens after a cue is started."""

    NONE = "none"
    """Stop and wait for the next GO."""
    AUTO_CONTINUE = "auto_continue"
    """Start the next cue once this cue's post-wait has elapsed."""
    AUTO_FOLLOW = "auto_follow"
    """Start the next cue when this cue finishes."""


class CueBase(CuteyModel):
    """Fields shared by every kind of cue."""

    dump_first: ClassVar[tuple[str, ...]] = ("type", "id")

    id: CueId = Field(default_factory=new_id, description="Stable id used by references.")
    number: CueNumber = ""
    name: str = ""
    notes: str = ""
    color: str | None = Field(None, description="A color name or #rrggbb.")
    armed: bool = True
    flagged: bool = False
    pre_wait: Duration = 0.0
    post_wait: Duration = 0.0
    continue_mode: ContinueMode = Field(ContinueMode.NONE, alias="continue")

    def label(self) -> str:
        """A short description for messages: 'cue 12' or 'memo cue <id>'."""
        if self.number:
            return f"cue {self.number}"
        return f"{getattr(self, 'type', 'unknown')} cue {self.id!r}"


class TargetingCue(CueBase):
    """A cue that acts on another cue (or cue list)."""

    target: CueId = Field(description="Id of the cue or cue list this cue acts on.")
