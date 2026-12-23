"""Command line interface: ``cute validate``, ``cute convert``, ``cute export``, ``cute schema``, ..."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from cute import io
from cute.locate import describe
from cute.model import Show


def _report(path: str, error: Exception, data: Any = None) -> None:
    if isinstance(error, ValidationError):
        for e in error.errors():
            print(f"{path}: {describe(e, data)}", file=sys.stderr)
    else:
        print(f"{path}: {error}", file=sys.stderr)


def _load(path: str):
    data = None
    try:
        data = io.parse(Path(path).read_text(encoding="utf-8"), io.format_for(path))
        return Show.model_validate(data)
    except (ValidationError, ValueError, OSError, yaml.YAMLError, json.JSONDecodeError) as e:
        _report(path, e, data)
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
            for cue in show.media_cues():
                media = show.media_path(cue)
                if (base / media).is_file():
                    continue
                if cue.source:
                    print(f"{path}: warning: {cue.label()}: {media} not downloaded yet (run: cute media fetch {path})")
                else:
                    print(f"{path}: warning: {cue.label()}: file not found: {media}")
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


def _export_qlc(show: Show, args: argparse.Namespace) -> int:
    import os

    from cute.export.qlc import to_qlc

    source = Path(args.input).resolve().parent
    if args.output in (None, "-"):
        out = source / f"{Path(args.input).stem}.qxw"
    else:
        out = Path(args.output)
    archive = out.suffix.lower() == ".zip"
    folder = out.resolve().parent
    prefix = os.path.relpath(source, folder).replace(os.sep, "/")
    result = to_qlc(show, out.stem, "" if prefix == "." else prefix)
    folder.mkdir(parents=True, exist_ok=True)
    if archive:
        out.write_bytes(result.zip())
        print(f"wrote {out} ({', '.join(f.name for f in result.files)}; {result.cue_count} cues)", file=sys.stderr)
    else:
        for f in result.files:
            (folder / f.name).write_text(f.text, encoding="utf-8")
            print(f"wrote {folder / f.name}", file=sys.stderr)
        print(f"({result.cue_count} cues)", file=sys.stderr)
    for line in result.setup_sheet:
        print(line, file=sys.stderr)
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    from cute.export.qlab import to_applescript

    show = _load(args.input)
    if show is None:
        return 1
    if args.target == "qlc":
        if args.media_root is not None or args.media_folder is not None:
            print("--media-root and --media-folder are for qlab; QLC+ media paths are relative to the workspace", file=sys.stderr)
            return 2
        return _export_qlc(show, args)
    if args.output is None:
        args.output = "-"
    if args.media_folder is not None:
        root, relative_to = args.media_folder or None, "media"
    else:
        root, relative_to = args.media_root, "show"
    script, plan = to_applescript(show, Path(args.input).parent, root, relative_to)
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


def cmd_media_fetch(args: argparse.Namespace) -> int:
    from cute.fetch import FetchStatus, fetch_media

    show = _load(args.input)
    if show is None:
        return 1
    results = fetch_media(show, Path(args.input).parent, force=args.force)
    if not results:
        print("no cues have a source URL")
    for r in results:
        if r.status is FetchStatus.DOWNLOADED:
            cues = [c for c in show.media_cues() if show.media_path(c) == r.path]
            unpinned_url = not any(c.sha256 for c in cues) and any(isinstance(c.source, str) for c in cues)
            hint = f" (sha256: {r.sha256}; add it to the cue to pin this version)" if unpinned_url else ""
            print(f"downloaded {r.path}{hint}")
        elif r.status is FetchStatus.PRESENT:
            print(f"present    {r.path}")
        elif r.status is FetchStatus.VERIFIED:
            print(f"verified   {r.path}")
        else:
            print(f"{r.status.value:<10} {r.path}: {r.message}", file=sys.stderr)
    return 0 if all(r.ok for r in results) else 1


def cmd_drive_login(args: argparse.Namespace) -> int:
    from cute.drive import DriveError
    from cute.google_auth import login

    try:
        saved = login(args.client_secrets)
    except DriveError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"signed in; token saved to {saved}")
    return 0


def cmd_drive_logout(args: argparse.Namespace) -> int:
    from cute.google_auth import logout

    print("signed out" if logout() else "wasn't signed in")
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


def cmd_serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn
    except ImportError:
        print("cute serve needs the web extra: pip install 'cute[web]'", file=sys.stderr)
        return 1
    from cute.web.app import STATIC_DIR

    if not STATIC_DIR.is_dir():
        print(
            f"note: no built frontend in {STATIC_DIR}; only the API is served "
            "(build it with: cd web && npm install && npm run build)",
            file=sys.stderr,
        )
    uvicorn.run("cute.web.app:app", host=args.host, port=args.port, reload=args.reload)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cute", description="Work with cue list files.")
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
    p.add_argument(
        "target",
        choices=["qlab", "qlc"],
        help="qlab: an AppleScript that builds the cues in QLab 5; "
        "qlc: a QLC+ 4 workspace (.qxw) and the fixture definitions it needs",
    )
    p.add_argument("input")
    p.add_argument(
        "-o",
        "--output",
        help="qlab: output file, or - for standard output (default). "
        "qlc: the workspace file (default: next to the show, named after it); "
        "fixture definitions go beside it. A .zip name writes everything into one archive.",
    )
    where = p.add_mutually_exclusive_group()
    where.add_argument(
        "--media-root",
        metavar="PATH",
        help="the show folder's path on the Mac (media paths start there, as in the show); "
        "if neither option is given, the script asks for the show folder",
    )
    where.add_argument(
        "--media-folder",
        metavar="PATH",
        nargs="?",
        const="",
        help="point at the media folder itself (the show's media_dir) instead; "
        "without a PATH, the script asks for it",
    )
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("media", help="work with a show's media files")
    media = p.add_subparsers(dest="media_command", required=True)
    p = media.add_parser("fetch", help="download media from the cues' source URLs")
    p.add_argument("input")
    p.add_argument("--force", action="store_true", help="download again even if the file is already there")
    p.set_defaults(func=cmd_media_fetch)

    p = sub.add_parser("drive", help="sign in to Google Drive, for fetching media from it")
    drive = p.add_subparsers(dest="drive_command", required=True)
    p = drive.add_parser("login", help="sign in through the browser (read-only access)")
    p.add_argument(
        "--client-secrets",
        metavar="PATH",
        help="your Google OAuth client JSON (a 'Desktop app' client); "
        "default: ~/.config/cute/google-client.json or $CUTE_GOOGLE_CLIENT_SECRETS",
    )
    p.set_defaults(func=cmd_drive_login)
    p = drive.add_parser("logout", help="forget the saved Google sign-in")
    p.set_defaults(func=cmd_drive_logout)

    p = sub.add_parser("schema", help="print the JSON Schema for show files")
    p.add_argument("-o", "--output", help="write to this file instead of standard output")
    p.set_defaults(func=cmd_schema)

    p = sub.add_parser("serve", help="run the web app")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--reload", action="store_true", help="restart when the code changes (development)")
    p.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
