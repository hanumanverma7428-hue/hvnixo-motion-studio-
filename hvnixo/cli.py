"""Agent-friendly command line interface. JSON mode emits one result object."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from hvnixo.engine.media import inspect_media
from hvnixo.engine.presets import list_presets, load_preset
from hvnixo.engine.project import apply_preset, load_project, new_project, validate_project
from hvnixo.engine.renderer import EXPORT_PRESETS, RenderError, inspect_project_media, render_project

REQUIRED_FILTERS = {"overlay", "xfade", "drawtext", "subtitles", "zoompan", "sidechaincompress"}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hvnixo", description="Agent-first FFmpeg documentary engine")
    sub = parser.add_subparsers(dest="cmd", required=True)

    doctor = sub.add_parser("doctor", help="check FFmpeg binaries and key filters")
    doctor.add_argument("--json", action="store_true")

    init = sub.add_parser("init", help="create a project skeleton without overwriting existing files")
    init.add_argument("name")
    init.add_argument("--output", default=".")
    init.add_argument("--json", action="store_true")

    validate = sub.add_parser("validate", help="validate a project JSON file")
    validate.add_argument("project")
    validate.add_argument("--check-media", action="store_true", help="also require all referenced files to exist")
    validate.add_argument("--json", action="store_true")

    inspect = sub.add_parser("inspect", help="inspect media referenced by a project")
    inspect.add_argument("project")
    inspect.add_argument("--json", action="store_true")

    media = sub.add_parser("inspect-media", help="inspect one media file with ffprobe")
    media.add_argument("path")
    media.add_argument("--json", action="store_true")

    presets = sub.add_parser("presets", help="list the included documentary style presets")
    presets.add_argument("--json", action="store_true")

    apply = sub.add_parser("apply-preset", help="apply a reusable preset to project clips")
    apply.add_argument("project")
    apply.add_argument("preset")
    apply.add_argument("--json", action="store_true")

    render = sub.add_parser("render", help="render and verify a project")
    render.add_argument("project")
    render.add_argument("--output")
    render.add_argument("--quality", choices=["draft", "1080p", "4k"], default="1080p")
    render.add_argument("--profile", choices=sorted(EXPORT_PRESETS), help="youtube, shorts, or square output size")
    render.add_argument("--overwrite", action="store_true")
    render.add_argument("--timeout", type=float, default=1800)
    render.add_argument("--progress", action="store_true", help="write JSONL progress events to stderr")
    render.add_argument("--json", action="store_true")
    return parser


def _doctor() -> dict[str, Any]:
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    version = None
    filters: list[str] = []
    encoders: list[str] = []
    if ffmpeg:
        version_result = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, timeout=15)
        version = version_result.stdout.splitlines()[0] if version_result.stdout else None
        filter_result = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True,
                                       text=True, timeout=20)
        output = filter_result.stdout + filter_result.stderr
        filters = sorted(name for name in REQUIRED_FILTERS if name in output.split())
        encoder_result = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True,
                                        text=True, timeout=20)
        if "libx264" in encoder_result.stdout + encoder_result.stderr:
            encoders.append("libx264")
        if "aac" in encoder_result.stdout + encoder_result.stderr:
            encoders.append("aac")
    missing_filters = sorted(REQUIRED_FILTERS - set(filters))
    missing_encoders = sorted({"libx264", "aac"} - set(encoders))
    ok = bool(ffmpeg and ffprobe and not missing_filters and not missing_encoders)
    return {"ok": ok, "ffmpeg": ffmpeg, "ffmpeg_version": version, "ffprobe": ffprobe,
            "required_filters": sorted(REQUIRED_FILTERS), "available_filters": filters,
            "missing_filters": missing_filters, "encoders": encoders,
            "missing_encoders": missing_encoders}


def _emit(value: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(value, ensure_ascii=False, indent=2))
    elif isinstance(value, dict):
        print(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        print(value)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    json_mode = bool(getattr(args, "json", False))
    try:
        if args.cmd == "doctor":
            result = _doctor()
            _emit(result if json_mode else _doctor_summary(result), json_mode)
            return 0 if result["ok"] else 2
        if args.cmd == "init":
            if Path(args.name).name != args.name or args.name in (".", ".."):
                raise ValueError("name must be a single folder name, not a path.")
            directory = Path(args.output).expanduser() / args.name
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "media").mkdir(exist_ok=True)
            project_file = directory / "project.json"
            if project_file.exists():
                raise FileExistsError(f"Refusing to overwrite existing project: {project_file}")
            project_file.write_text(json.dumps(new_project(args.name), indent=2) + "\n", encoding="utf-8")
            _emit({"ok": True, "project": str(project_file.resolve())}, json_mode)
            return 0
        if args.cmd == "validate":
            project_file = Path(args.project).expanduser().resolve()
            project = load_project(project_file)
            errors = validate_project(project, project_file.parent, check_files=args.check_media)
            _emit({"ok": not errors, "project": str(project_file), "errors": errors}, json_mode)
            return 0 if not errors else 1
        if args.cmd == "inspect":
            result = inspect_project_media(args.project)
            _emit(result, json_mode)
            return 0 if result.get("ok") else 1
        if args.cmd == "inspect-media":
            result = inspect_media(args.path)
            _emit(result, json_mode)
            return 0
        if args.cmd == "presets":
            result = list_presets()
            _emit(result, json_mode)
            return 0
        if args.cmd == "apply-preset":
            project_file = Path(args.project).expanduser().resolve()
            project = load_project(project_file)
            updated = apply_preset(project, load_preset(args.preset))
            errors = validate_project(updated)
            if errors:
                raise ValueError("\n".join(errors))
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=project_file.parent,
                                             prefix=f".{project_file.name}.", suffix=".tmp", delete=False) as fh:
                temp_file = Path(fh.name)
                fh.write(json.dumps(updated, indent=2, ensure_ascii=False) + "\n")
            temp_file.replace(project_file)
            _emit({"ok": True, "project": str(project_file), "preset": args.preset}, json_mode)
            return 0
        if args.cmd == "render":
            if args.timeout <= 0:
                raise ValueError("--timeout must be greater than zero.")
            callback = (lambda event: print(json.dumps(event), file=sys.stderr, flush=True)) if args.progress else None
            result = render_project(args.project, args.output, args.quality, args.overwrite,
                                   args.profile, args.timeout, callback)
            _emit(result, json_mode)
            return 0
    except Exception as exc:
        failure: dict[str, Any] = {"status": "failed", "error": {
            "kind": getattr(exc, "kind", "invalid_request"), "message": str(exc)}}
        if getattr(exc, "log", None):
            failure["error"]["log"] = exc.log
        if json_mode:
            _emit(failure, True)
        else:
            print(f"Failed: {failure['error']['message']}", file=sys.stderr)
            if failure["error"].get("log"):
                print(f"Log: {failure['error']['log']}", file=sys.stderr)
        return 1
    return 2


def _doctor_summary(result: dict[str, Any]) -> str:
    return (f"FFmpeg: {result['ffmpeg_version'] or 'NOT FOUND'}\n"
            f"FFprobe: {result['ffprobe'] or 'NOT FOUND'}\n"
            f"Missing required filters: {', '.join(result['missing_filters']) or 'none'}\n"
            f"Encoders: {', '.join(result['encoders']) or 'none'}\n"
            f"Missing required encoders: {', '.join(result['missing_encoders']) or 'none'}")


if __name__ == "__main__":
    raise SystemExit(main())
