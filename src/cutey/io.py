"""Reading and writing shows as YAML or JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

import yaml

from cutey.model import Show
from cutey.units import SourceFloat, SourceInt, float_with_source, int_with_source

Format = Literal["yaml", "json"]

_SUFFIXES: dict[str, Format] = {".yaml": "yaml", ".yml": "yaml", ".json": "json"}


class _Loader(yaml.SafeLoader):
    """A safe YAML loader whose numbers remember their original text."""


def _construct_float(loader: yaml.SafeLoader, node: yaml.ScalarNode) -> float:
    value = SourceFloat(loader.construct_yaml_float(node))
    value.source = node.value
    return value


def _construct_int(loader: yaml.SafeLoader, node: yaml.ScalarNode) -> int:
    value = SourceInt(loader.construct_yaml_int(node))
    value.source = node.value
    return value


_Loader.add_constructor("tag:yaml.org,2002:float", _construct_float)
_Loader.add_constructor("tag:yaml.org,2002:int", _construct_int)


class _Dumper(yaml.SafeDumper):
    """Writes lists of plain values on one line: channels: [L, R]."""


def _represent_list(dumper: yaml.SafeDumper, data: list) -> yaml.Node:
    flow = all(isinstance(item, (str, int, float, bool)) or item is None for item in data)
    return dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=flow)


_Dumper.add_representer(list, _represent_list)


def format_for(path: str | Path) -> Format:
    suffix = Path(path).suffix.lower()
    try:
        return _SUFFIXES[suffix]
    except KeyError:
        raise ValueError(
            f"cannot tell the format of {str(path)!r} from its extension; "
            "use .yaml, .yml or .json"
        ) from None


def parse(text: str, fmt: Format = "yaml") -> Any:
    """Parse text into plain data, without validating it."""
    if fmt == "yaml":
        return yaml.load(text, Loader=_Loader)
    return json.loads(text, parse_float=float_with_source, parse_int=int_with_source)


def loads(text: str, fmt: Format = "yaml") -> Show:
    """Read a show from YAML or JSON text."""
    return Show.model_validate(parse(text, fmt))


def load(path: str | Path) -> Show:
    """Read a show from a .yaml, .yml or .json file."""
    path = Path(path)
    return loads(path.read_text(encoding="utf-8"), format_for(path))


def to_data(show: Show) -> dict[str, Any]:
    """The show as plain data, leaving out fields that hold their defaults."""
    return show.model_dump(mode="json", exclude_defaults=True)


def dumps(show: Show, fmt: Format = "yaml") -> str:
    """Write a show as YAML or JSON text."""
    return dump_data(to_data(show), fmt)


def dump_data(data: Any, fmt: Format = "yaml") -> str:
    """Write plain data (e.g. a show that doesn't validate yet) as YAML or JSON text."""
    if fmt == "yaml":
        return yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True)
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def dump(show: Show, path: str | Path) -> None:
    """Write a show to a .yaml, .yml or .json file."""
    path = Path(path)
    path.write_text(dumps(show, format_for(path)), encoding="utf-8")


def json_schema() -> dict[str, Any]:
    """The JSON Schema for show files, for editors and other validators."""
    schema = Show.model_json_schema(by_alias=True)
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **schema}
