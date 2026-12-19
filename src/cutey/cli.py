"""Command line interface: ``cutey validate``, ``cutey convert``, ``cutey schema``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError

from cutey import io
from cutey.model import AudioCue


def _format_location(loc: tuple[int | str, ...]) -> str:
    out = ""
    for part in loc:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out or "(show)"


def _report(path: str, error: Exception) -> None:
    if isinstance(error, ValidationError):
        for e in error.errors():
            print(f"{path}: {_format_location(e['loc'])}: {e['msg']}", file=sys.stderr)
    else:
        print(f"{path}: {error}", file=sys.stderr)


def _load(path: str):
    try:
        return io.load(path)
    except (ValidationError, ValueError, OSError, yaml.YAMLError, json.JSONDecodeError) as e:
        _report(path, e)
        return None


def cmd_validate(args: argparse.Namespace) -> int:
    failed = 0
    for path in args.files:
        show = _load(path)
        if show is None:
            failed += 1
        else:
            count = sum(1 for _ in show.walk())
            print(f"{path}: ok ({len(show.cue_lists)} cue lists, {count} cues)")
            for warning in show.warnings():
                print(f"{path}: warning: {warning}")
            base = Path(path).parent
            for cue in show.walk():
                if isinstance(cue, AudioCue) and not (base / cue.file).is_file():
                    print(f"{path}: warning: {cue.label()}: file not found: {cue.file}")
    return 1 if failed else 0


def cmd_convert(args: argparse.Namespace) -> int:
    show = _load(args.input)
    if show is None:
        return 1
    if args.output == "-":
        sys.stdout.write(io.dumps(show, args.to or "yaml"))
    else:
        io.dump(show, args.output)
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    from cutey.export.qlab import to_applescript

    show = _load(args.input)
    if show is None:
        return 1
    script, plan = to_applescript(show, Path(args.input).parent, args.media_root)
    if args.output == "-":
        sys.stdout.write(script)
    else:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(script, encoding="utf-8")
        print(f"wrote {out} ({plan.cue_count} cues)", file=sys.stderr)
    for line in plan.setup_sheet():
        print(line, file=sys.stderr)
    for warning in plan.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    return 0


def cmd_schema(args: argparse.Namespace) -> int:
    text = json.dumps(io.json_schema(), indent=2) + "\n"
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cutey", description="Work with cue list files.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("validate", help="check show files for errors")
    p.add_argument("files", nargs="+")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("convert", help="rewrite a show file as YAML or JSON")
    p.add_argument("input")
    p.add_argument("output", help="output file, or - for standard output")
    p.add_argument("--to", choices=["yaml", "json"], help="format when writing to standard output")
    p.set_defaults(func=cmd_convert)

    p = sub.add_parser("export", help="export a show for another tool")
    p.add_argument("target", choices=["qlab"], help="qlab: an AppleScript that builds the cues in QLab 5")
    p.add_argument("input")
    p.add_argument("-o", "--output", default="-", help="output file, or - for standard output (default)")
    p.add_argument(
        "--media-root",
        help="the show folder's path on the Mac; if omitted, the script asks for it",
    )
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("schema", help="print the JSON Schema for show files")
    p.add_argument("-o", "--output", help="write to this file instead of standard output")
    p.set_defaults(func=cmd_schema)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
