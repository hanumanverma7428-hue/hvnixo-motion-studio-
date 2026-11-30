"""Project creation and schema-v1 validation.

Project files are data, never executable instructions. Paths are resolved by the
renderer relative to the project file unless they are absolute.
"""
from __future__ import annotations

import json
import math
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

TRANSITIONS = {
    "fade", "wipeleft", "wiperight", "wipeup", "wipedown", "slideleft",
    "slideright", "slideup", "slidedown", "circleopen", "circleclose",
    "dissolve", "pixelize", "radial", "smoothleft", "smoothright",
}
EFFECTS = {
    "vintage", "black_white", "cinematic", "warm", "cool", "documentary",
    "soft", "sharpen", "film_grain", "sepia", "vignette", "letterbox",
}
ANIMATIONS = {"none", "zoom_in", "zoom_out", "pan_left", "pan_right", "shake", "keyframes"}
POSITIONS = {"top", "center", "bottom", "lower_third", "top_left", "top_right",
             "bottom_left", "bottom_right"}
OVERLAY_POSITIONS = {"top_left", "top_right", "bottom_left", "bottom_right", "center"}
OVERLAY_ANIMATIONS = {"none", "fade", "slide_left", "slide_right", "slide_up", "slide_down"}
COLOR_NAMES = {"black", "white", "transparent", "navy", "darkslategray"}


def new_project(name: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "name": name,
        "settings": {"width": 1920, "height": 1080, "fps": 30, "background": "black"},
        "clips": [],
        "overlays": [],
        "titles": [],
        "audio": [],
        "captions": None,
        "output": {"filename": "final.mp4"},
    }


def _number(value: Any, *, minimum: float | None = None,
            maximum: float | None = None, integer: bool = False) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if not math.isfinite(value):
        return False
    if integer and not isinstance(value, int):
        return False
    if minimum is not None and value < minimum:
        return False
    if maximum is not None and value > maximum:
        return False
    return True


def _valid_color(value: Any) -> bool:
    return isinstance(value, str) and bool(
        re.fullmatch(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?", value)
        or value.lower() in COLOR_NAMES
    )


def _check_source(source: Any, label: str, errors: list[str],
                  base_dir: Path | None, check_files: bool) -> None:
    if isinstance(source, dict):
        if source.get("type") != "color" or not _valid_color(source.get("color")):
            errors.append(f"{label} must be a file path or {{type: 'color', color: '#RRGGBB'}}.")
        return
    if not isinstance(source, str) or not source.strip():
        errors.append(f"{label} is required.")
        return
    if check_files and base_dir is not None:
        path = Path(source).expanduser()
        if not path.is_absolute():
            path = base_dir / path
        if not path.is_file():
            errors.append(f"{label} file not found: {source}.")


def _check_timing(item: dict[str, Any], label: str, errors: list[str]) -> None:
    if not _number(item.get("start", 0), minimum=0):
        errors.append(f"{label}.start must be a finite number >= 0.")
    if not _number(item.get("duration"), minimum=0.001):
        errors.append(f"{label}.duration must be a finite number > 0.")


def validate_project(project: Any, project_dir: str | Path | None = None,
                     check_files: bool = False) -> list[str]:
    """Return all schema/media-path errors without invoking FFmpeg."""
    errors: list[str] = []
    if not isinstance(project, dict):
        return ["Project root must be a JSON object."]
    if isinstance(project.get("schema_version"), bool) or project.get("schema_version") != 1:
        errors.append("schema_version must be 1.")
    base_dir = Path(project_dir).expanduser().resolve() if project_dir else None

    settings = project.get("settings")
    if not isinstance(settings, dict):
        errors.append("settings must be an object.")
        settings = {}
    for key in ("width", "height"):
        if not _number(settings.get(key), minimum=16, maximum=16384, integer=True):
            errors.append(f"settings.{key} must be an integer from 16 to 16384.")
        elif settings[key] % 2:
            errors.append(f"settings.{key} must be even for yuv420p output.")
    if not _number(settings.get("fps"), minimum=1, maximum=120):
        errors.append("settings.fps must be a finite number from 1 to 120.")
    if "background" in settings and not _valid_color(settings["background"]):
        errors.append("settings.background must be a supported color name or #RRGGBB.")
    if settings.get("fit", "crop") not in ("crop", "pad"):
        errors.append("settings.fit must be 'crop' or 'pad'.")

    clips = project.get("clips")
    if not isinstance(clips, list) or not clips:
        errors.append("clips must be a non-empty array.")
        clips = []
    for i, clip in enumerate(clips):
        label = f"clips[{i}]"
        if not isinstance(clip, dict):
            errors.append(f"{label} must be an object.")
            continue
        _check_source(clip.get("source"), f"{label}.source", errors, base_dir, check_files)
        if not _number(clip.get("duration"), minimum=0.001):
            errors.append(f"{label}.duration must be a finite number > 0.")
        if not _number(clip.get("start", 0), minimum=0):
            errors.append(f"{label}.start must be a finite number >= 0.")
        effects = clip.get("effects", [])
        if not isinstance(effects, list):
            errors.append(f"{label}.effects must be an array.")
        else:
            for effect in effects:
                if not isinstance(effect, str) or effect not in EFFECTS:
                    errors.append(f"{label} has unsupported effect {effect!r}.")
        transition = clip.get("transition", {})
        if transition is not None:
            if not isinstance(transition, dict):
                errors.append(f"{label}.transition must be an object.")
            else:
                kind = transition.get("type", "fade")
                duration = transition.get("duration", 0)
                if not isinstance(kind, str) or kind not in TRANSITIONS:
                    errors.append(f"{label} has unsupported transition {kind!r}.")
                if not _number(duration, minimum=0):
                    errors.append(f"{label}.transition.duration must be >= 0.")
        animation = clip.get("animation", {})
        if not isinstance(animation, dict):
            errors.append(f"{label}.animation must be an object.")
        else:
            kind = animation.get("type", "none")
            if not isinstance(kind, str) or kind not in ANIMATIONS:
                errors.append(f"{label} has unsupported animation {kind!r}.")
            if kind == "keyframes":
                frames = animation.get("keyframes")
                if not isinstance(frames, list) or len(frames) < 2:
                    errors.append(f"{label}.animation.keyframes needs at least two frames.")
                else:
                    last_t = -1.0
                    for j, frame in enumerate(frames):
                        if not isinstance(frame, dict):
                            errors.append(f"{label}.animation.keyframes[{j}] must be an object.")
                            continue
                        t = frame.get("t")
                        if not _number(t, minimum=0) or t <= last_t:
                            errors.append(f"{label}.animation.keyframes[{j}].t must increase from 0.")
                        else:
                            last_t = t
                        if not _number(frame.get("zoom", 1), minimum=1, maximum=2):
                            errors.append(f"{label}.animation.keyframes[{j}].zoom must be 1..2.")
                        for axis in ("x", "y"):
                            if not _number(frame.get(axis, 0.5), minimum=0, maximum=1):
                                errors.append(f"{label}.animation.keyframes[{j}].{axis} must be 0..1.")
                    if _number(clip.get("duration"), minimum=0.001) and last_t > clip["duration"]:
                        errors.append(f"{label}.animation.keyframes must stay within clip duration.")

    _validate_timed_layers(project.get("overlays", []), "overlays", errors,
                           base_dir, check_files)
    _validate_timed_layers(project.get("titles", []), "titles", errors,
                           base_dir, check_files)

    audio = project.get("audio", [])
    if not isinstance(audio, list):
        errors.append("audio must be an array.")
        audio = []
    for i, track in enumerate(audio):
        label = f"audio[{i}]"
        if not isinstance(track, dict):
            errors.append(f"{label} must be an object.")
            continue
        _check_source(track.get("source"), f"{label}.source", errors, base_dir, check_files)
        if not _number(track.get("start", 0), minimum=0):
            errors.append(f"{label}.start must be a finite number >= 0.")
        if not _number(track.get("source_start", 0), minimum=0):
            errors.append(f"{label}.source_start must be a finite number >= 0.")
        if "duration" in track and not _number(track["duration"], minimum=0.001):
            errors.append(f"{label}.duration must be a finite number > 0.")
        if not _number(track.get("volume", 1), minimum=0, maximum=4):
            errors.append(f"{label}.volume must be 0..4.")
        for fade in ("fade_in", "fade_out"):
            if not _number(track.get(fade, 0), minimum=0):
                errors.append(f"{label}.{fade} must be >= 0.")
        if not isinstance(track.get("role", ""), str) or track.get("role", "") not in ("", "voice", "narration", "music", "sfx"):
            errors.append(f"{label}.role must be voice, narration, music, sfx, or omitted.")
        if "ducking" in track and not isinstance(track["ducking"], bool):
            errors.append(f"{label}.ducking must be boolean.")
        if "loop" in track and not isinstance(track["loop"], bool):
            errors.append(f"{label}.loop must be boolean.")

    captions = project.get("captions")
    if captions is not None:
        caption_path = captions.get("source", captions.get("path")) if isinstance(captions, dict) else captions
        if not isinstance(caption_path, str) or not caption_path.strip():
            errors.append("captions must be a path or an object with a source path.")
        elif check_files and base_dir is not None:
            path = Path(caption_path).expanduser()
            if not path.is_absolute():
                path = base_dir / path
            if not path.is_file():
                errors.append(f"captions file not found: {caption_path}.")
        if isinstance(captions, dict):
            style = captions.get("style", {})
            if not isinstance(style, dict):
                errors.append("captions.style must be an object.")
            else:
                for name in ("font_name", "primary_color", "outline_color"):
                    if name in style and (not isinstance(style[name], str)
                                          or any(char in style[name] for char in ",:'\n\r")):
                        errors.append(f"captions.style.{name} contains unsupported characters.")
                for name in ("primary_color", "outline_color"):
                    if name in style and not re.fullmatch(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?", style[name]):
                        errors.append(f"captions.style.{name} must be #RRGGBB or #RRGGBBAA.")
                if "font_size" in style and not _number(style["font_size"], minimum=8, maximum=160):
                    errors.append("captions.style.font_size must be 8..160.")
                if "alignment" in style and style["alignment"] not in (1, 2, 3, 4, 5, 6, 7, 8, 9):
                    errors.append("captions.style.alignment must be 1..9.")

    output = project.get("output", {})
    if not isinstance(output, dict) or not isinstance(output.get("filename", "final.mp4"), str):
        errors.append("output.filename must be a string.")
    return errors


def _validate_timed_layers(items: Any, name: str, errors: list[str],
                           base_dir: Path | None, check_files: bool) -> None:
    if not isinstance(items, list):
        errors.append(f"{name} must be an array.")
        return
    for i, item in enumerate(items):
        label = f"{name}[{i}]"
        if not isinstance(item, dict):
            errors.append(f"{label} must be an object.")
            continue
        _check_timing(item, label, errors)
        if name == "overlays":
            _check_source(item.get("source"), f"{label}.source", errors, base_dir, check_files)
            if not _number(item.get("source_start", 0), minimum=0):
                errors.append(f"{label}.source_start must be a finite number >= 0.")
            if "position" in item and (not isinstance(item["position"], str)
                                        or item["position"] not in OVERLAY_POSITIONS):
                errors.append(f"{label}.position is unsupported.")
            if not isinstance(item.get("animation", "none"), str) or item.get("animation", "none") not in OVERLAY_ANIMATIONS:
                errors.append(f"{label}.animation is unsupported.")
            if "animation_duration" in item and not _number(item["animation_duration"], minimum=0, maximum=3):
                errors.append(f"{label}.animation_duration must be 0..3 seconds.")
            for key in ("x", "y", "width", "height"):
                if key in item and not _number(item[key], minimum=0 if key in ("x", "y") else 1):
                    errors.append(f"{label}.{key} must be a finite non-negative number.")
            if "opacity" in item and not _number(item["opacity"], minimum=0, maximum=1):
                errors.append(f"{label}.opacity must be 0..1.")
        else:
            if not isinstance(item.get("text"), str) or not item["text"].strip():
                errors.append(f"{label}.text is required.")
            if not isinstance(item.get("position", "center"), str) or item.get("position", "center") not in POSITIONS:
                errors.append(f"{label}.position is unsupported.")
            if not isinstance(item.get("animation", "fade"), str) or item.get("animation", "fade") not in ("none", "fade", "slide_up", "slide_left"):
                errors.append(f"{label}.animation is unsupported.")
            for key in ("font_size",):
                if key in item and not _number(item[key], minimum=8, maximum=240):
                    errors.append(f"{label}.{key} must be 8..240.")
            for key in ("color", "box_color"):
                if key in item and not _valid_color(item[key]):
                    errors.append(f"{label}.{key} must be a supported color.")
            if "box" in item and not isinstance(item["box"], bool):
                errors.append(f"{label}.box must be boolean.")
            if "font_file" in item and not isinstance(item["font_file"], str):
                errors.append(f"{label}.font_file must be a path string.")
            elif "font_file" in item and check_files and base_dir is not None:
                font = Path(item["font_file"]).expanduser()
                if not font.is_absolute():
                    font = base_dir / font
                if not font.is_file():
                    errors.append(f"{label}.font_file not found: {item['font_file']}.")


def apply_preset(project: dict[str, Any], preset: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(project)
    result.setdefault("style", {}).update(preset.get("style", {}))
    for clip in result.get("clips", []):
        clip.setdefault("effects", [])
        for effect in preset.get("effects", []):
            if effect not in clip["effects"]:
                clip["effects"].append(effect)
    result.setdefault("metadata", {})["preset"] = preset.get("id")
    return result


def load_project(path: str | Path) -> dict[str, Any]:
    """Load a JSON project with a useful parse error for CLI and agents."""
    project_path = Path(path)
    try:
        value = json.loads(project_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}") from exc
    if not isinstance(value, dict):
        raise ValueError("Project root must be a JSON object.")
    return value
