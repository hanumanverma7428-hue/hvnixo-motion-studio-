"""Deterministic FFmpeg renderer for JSON documentary/video projects."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from hvnixo.engine.media import ffprobe_json, inspect_media
from hvnixo.engine.project import TRANSITIONS, load_project, validate_project

QUALITY = {"draft": "28", "1080p": "20", "4k": "19"}
EXPORT_PRESETS = {
    "youtube": {"width": 1920, "height": 1080, "fps": 30},
    "shorts": {"width": 1080, "height": 1920, "fps": 30},
    "square": {"width": 1080, "height": 1080, "fps": 30},
}
EFFECT_FILTERS = {
    "vintage": "eq=saturation=0.72:contrast=1.08:brightness=0.02",
    "black_white": "hue=s=0",
    "cinematic": "eq=contrast=1.12:saturation=0.88:brightness=-0.02",
    "warm": "colorbalance=rs=0.06:gs=0.02:bs=-0.04",
    "cool": "colorbalance=rs=-0.04:gs=0.01:bs=0.06",
    "documentary": "eq=contrast=1.08:saturation=0.82",
    "soft": "gblur=sigma=0.7",
    "sharpen": "unsharp=5:5:0.8:3:3:0.0",
    "film_grain": "noise=alls=8:allf=t",
    "sepia": "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131:0",
    "vignette": "vignette=PI/4",
    "letterbox": "drawbox=x=0:y=0:w=iw:h=ih*0.08:color=black:t=fill,drawbox=x=0:y=ih*0.92:w=iw:h=ih*0.08:color=black:t=fill",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


class RenderError(RuntimeError):
    def __init__(self, message: str, *, kind: str = "render_failed", log: str | None = None):
        super().__init__(message)
        self.kind = kind
        self.log = log


def _is_image(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_EXTENSIONS


def _color(value: str) -> str:
    return "0x" + value[1:] if value.startswith("#") else value


def _escape_filter_path(value: str | Path) -> str:
    text = str(value)
    return (text.replace("\\", "\\\\").replace(":", "\\:")
            .replace("'", "\\'").replace(",", "\\,").replace("[", "\\[").replace("]", "\\]"))


def _timeline(clips: list[dict[str, Any]]) -> tuple[float, list[float]]:
    lengths = [float(clip["duration"]) for clip in clips]
    elapsed = lengths[0]
    for index in range(1, len(clips)):
        transition = clips[index].get("transition") or {}
        overlap = float(transition.get("duration", 0))
        if overlap >= min(elapsed, lengths[index]) and overlap > 0:
            raise ValueError(f"clips[{index}] transition must be shorter than both adjacent clips.")
        elapsed += lengths[index] - overlap
    return elapsed, lengths


def _keyframe_expression(frames: list[dict[str, Any]], field: str, fps: float,
                         default: float) -> str:
    values = [(float(frame["t"]), float(frame.get(field, default))) for frame in frames]
    expression = f"{values[-1][1]:.6f}"
    for (t0, v0), (t1, v1) in reversed(list(zip(values, values[1:]))):
        progress = f"((on/{fps:.6f}-{t0:.6f})/{t1 - t0:.6f})"
        interpolated = f"({v0:.6f}+({v1 - v0:.6f})*{progress})"
        expression = f"if(lte(on/{fps:.6f},{t1:.6f}),{interpolated},{expression})"
    first_t, first_value = values[0]
    return f"if(lt(on/{fps:.6f},{first_t:.6f}),{first_value:.6f},{expression})"


def _animation_filters(animation: dict[str, Any], width: int, height: int,
                       fps: float, duration: float) -> list[str]:
    kind = animation.get("type", "none")
    center_x = "iw/2-iw/zoom/2"
    center_y = "ih/2-ih/zoom/2"
    if kind == "none":
        return []
    if kind == "zoom_in":
        return [f"zoompan=z='min(zoom+0.0015,1.18)':x='{center_x}':y='{center_y}':d=1:s={width}x{height}:fps={fps}"]
    if kind == "zoom_out":
        return [f"zoompan=z='if(eq(on,1),1.18,max(zoom-0.0015,1.0))':x='{center_x}':y='{center_y}':d=1:s={width}x{height}:fps={fps}"]
    if kind in ("pan_left", "pan_right"):
        direction = "1" if kind == "pan_left" else "-1"
        z = "1.15"
        x = f"(iw-iw/zoom)*on/max(1,{duration * fps:.6f})*{direction}"
        return [f"zoompan=z='{z}':x='{x}':y='{center_y}':d=1:s={width}x{height}:fps={fps}"]
    if kind == "shake":
        margin = max(4, min(12, width // 40, height // 40))
        return [f"crop=iw-{margin}:ih-{margin}:x='{margin / 2}+{margin / 3}*sin(25*t)':y='{margin / 2}+{margin / 3}*cos(23*t)'",
                f"scale={width}:{height}"]
    if kind == "keyframes":
        frames = animation["keyframes"]
        z = _keyframe_expression(frames, "zoom", fps, 1.0)
        x = _keyframe_expression(frames, "x", fps, 0.5)
        y = _keyframe_expression(frames, "y", fps, 0.5)
        return [f"zoompan=z='{z}':x='(iw-iw/zoom)*({x})':y='(ih-ih/zoom)*({y})':d=1:s={width}x{height}:fps={fps}"]
    raise ValueError(f"Unsupported animation: {kind}")


def _position(position: str, width: int, height: int) -> tuple[str, str]:
    positions = {
        "top": ("(w-text_w)/2", "64"),
        "center": ("(w-text_w)/2", "(h-text_h)/2"),
        "bottom": ("(w-text_w)/2", "h-text_h-72"),
        "lower_third": ("72", "h-text_h-120"),
        "top_left": ("64", "64"),
        "top_right": ("w-text_w-64", "64"),
        "bottom_left": ("64", "h-text_h-64"),
        "bottom_right": ("w-text_w-64", "h-text_h-64"),
    }
    return positions.get(position, positions["center"])


def _title_filter(title: dict[str, Any], text_file: Path, width: int,
                  height: int, total_duration: float, base: Path) -> str:
    start = float(title.get("start", 0))
    duration = float(title["duration"])
    end = min(total_duration, start + duration)
    x, y = _position(title.get("position", "center"), width, height)
    animation = title.get("animation", "fade")
    fade = min(0.4, duration / 2)
    alpha = "1"
    if animation == "fade":
        alpha = f"if(lt(t,{start + fade:.4f}),(t-{start:.4f})/{fade:.4f},if(gt(t,{end - fade:.4f}),({end:.4f}-t)/{fade:.4f},1))"
    elif animation == "slide_up":
        y = f"if(lt(t,{start + 0.45:.4f}),({y})+max(0,({start + 0.45:.4f}-t)*110),({y}))"
        alpha = f"if(lt(t,{start + fade:.4f}),(t-{start:.4f})/{fade:.4f},1)"
    elif animation == "slide_left":
        x = f"if(lt(t,{start + 0.45:.4f}),({x})+max(0,({start + 0.45:.4f}-t)*180),({x}))"
        alpha = f"if(lt(t,{start + fade:.4f}),(t-{start:.4f})/{fade:.4f},1)"
    options = [f"textfile='{_escape_filter_path(text_file)}'", "expansion=none",
               f"fontsize={int(title.get('font_size', 58))}",
               f"fontcolor={_color(title.get('color', '#FFFFFF'))}",
               f"x='{x}'", f"y='{y}'", f"alpha='{alpha}'",
               f"enable='between(t,{start:.4f},{end:.4f})'"]
    font_file = title.get("font_file")
    if font_file:
        font_path = Path(font_file).expanduser()
        if not font_path.is_absolute():
            font_path = base / font_path
        options.append(f"fontfile='{_escape_filter_path(font_path.resolve())}'")
    if title.get("box", False):
        box = _color(title.get("box_color", "#07101CCC"))
        options.extend(["box=1", f"boxcolor={box}", "boxborderw=24"])
    return "drawtext=" + ":".join(options)


def _ass_color(value: str) -> str:
    color = value.lstrip("#")
    if len(color) == 8:
        alpha, red, green, blue = color[6:8], color[0:2], color[2:4], color[4:6]
    else:
        alpha, red, green, blue = "00", color[0:2], color[2:4], color[4:6]
    return f"&H{alpha}{blue}{green}{red}"


def _caption_filter(captions: Any, base: Path) -> str:
    if isinstance(captions, str):
        source, style = captions, {}
    else:
        source = captions.get("source", captions.get("path"))
        style = captions.get("style", {})
    path = Path(source).expanduser()
    if not path.is_absolute():
        path = base / path
    options = [f"filename='{_escape_filter_path(path.resolve())}'"]
    if style:
        mapped = {
            "font_name": "FontName", "font_size": "FontSize", "outline": "Outline",
            "shadow": "Shadow", "margin_v": "MarginV", "alignment": "Alignment",
        }
        values = []
        for key, ass_key in mapped.items():
            if key in style:
                values.append(f"{ass_key}={style[key]}")
        for key, ass_key in (("primary_color", "PrimaryColour"), ("outline_color", "OutlineColour")):
            if key in style:
                values.append(f"{ass_key}={_ass_color(style[key])}")
        if values:
            options.append("force_style='" + ",".join(values) + "'")
    return "subtitles=" + ":".join(options)


def _overlay_position(layer: dict[str, Any]) -> tuple[str, str]:
    position = layer.get("position")
    presets = {
        "top_left": ("32", "32"), "top_right": ("W-w-32", "32"),
        "bottom_left": ("32", "H-h-32"), "bottom_right": ("W-w-32", "H-h-32"),
        "center": ("(W-w)/2", "(H-h)/2"),
    }
    if position in presets:
        return presets[position]
    return str(int(layer.get("x", 0))), str(int(layer.get("y", 0)))


def _prepare_inputs(project: dict[str, Any], base: Path, settings: dict[str, Any],
                    total_duration: float) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    command: list[str] = []
    clip_inputs: list[dict[str, Any]] = []
    overlay_inputs: list[dict[str, Any]] = []
    audio_inputs: list[dict[str, Any]] = []
    input_index = 0
    width, height, fps = int(settings["width"]), int(settings["height"]), float(settings["fps"])

    def resolve(source: Any) -> Path | None:
        if isinstance(source, dict):
            return None
        path = Path(source).expanduser()
        return path.resolve() if path.is_absolute() else (base / path).resolve()

    def add_video(source: Any, duration: float, start: float = 0) -> int:
        nonlocal input_index
        if isinstance(source, dict):
            color = _color(source["color"])
            command.extend(["-f", "lavfi", "-i",
                            f"color=c={color}:s={width}x{height}:r={fps}:d={duration}"])
        else:
            path = resolve(source)
            assert path is not None
            if _is_image(path):
                command.extend(["-loop", "1", "-framerate", str(fps),
                                "-t", str(start + duration), "-i", str(path)])
            else:
                info = inspect_media(path)
                if not info["has_video"]:
                    raise ValueError(f"Clip source has no video stream: {path}")
                if info["duration_seconds"] is not None and start + duration > info["duration_seconds"] + 0.05:
                    raise ValueError(f"Clip range exceeds media duration: {path}")
                command.extend(["-i", str(path)])
        result = input_index
        input_index += 1
        return result

    for clip in project["clips"]:
        clip_inputs.append({**clip, "input": add_video(clip["source"], float(clip["duration"]),
                                                        float(clip.get("start", 0)))})

    for layer in project.get("overlays", []):
        duration, start = float(layer["duration"]), float(layer.get("start", 0))
        path = resolve(layer["source"])
        if path is not None and not _is_image(path):
            info = inspect_media(path)
            if not info["has_video"]:
                raise ValueError(f"Overlay source has no video stream: {path}")
            if info["duration_seconds"] is not None and float(layer.get("source_start", 0)) + duration > info["duration_seconds"] + 0.05:
                raise ValueError(f"Overlay range exceeds media duration: {path}")
        idx = add_video(layer["source"], duration, start)
        overlay_inputs.append({**layer, "input": idx})

    for track in project.get("audio", []):
        path = resolve(track["source"])
        assert path is not None
        info = inspect_media(path)
        if not info["has_audio"]:
            raise ValueError(f"Audio source has no audio stream: {path}")
        start = float(track.get("source_start", 0))
        length = float(track.get("duration", max(0.001, total_duration - float(track.get("start", 0)))))
        if info["duration_seconds"] is not None and start >= info["duration_seconds"]:
            raise ValueError(f"Audio source_start is beyond media duration: {path}")
        if track.get("loop", False):
            command.extend(["-stream_loop", "-1"])
        command.extend(["-i", str(path)])
        audio_inputs.append({**track, "input": input_index, "resolved_source": str(path)})
        input_index += 1
    return command, clip_inputs, overlay_inputs, audio_inputs


def _build_filter_graph(project: dict[str, Any], base: Path, clip_inputs: list[dict[str, Any]],
                        overlay_inputs: list[dict[str, Any]], audio_inputs: list[dict[str, Any]],
                        text_dir: Path, total_duration: float) -> tuple[str, str, bool]:
    settings = project["settings"]
    width, height, fps = int(settings["width"]), int(settings["height"]), float(settings["fps"])
    fit = settings.get("fit", "crop")
    background = settings.get("background", "black")
    graph: list[str] = []
    clip_labels: list[str] = []
    for index, clip in enumerate(clip_inputs):
        idx = clip["input"]
        source = clip["source"]
        trim = f"trim=duration={clip['duration']}" if isinstance(source, dict) else f"trim=start={clip.get('start', 0)}:duration={clip['duration']}"
        filters = [trim, "setpts=PTS-STARTPTS"]
        if fit == "pad":
            filters.extend([f"scale={width}:{height}:force_original_aspect_ratio=decrease",
                            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={_color(background)}"])
        else:
            filters.extend([f"scale={width}:{height}:force_original_aspect_ratio=increase",
                            f"crop={width}:{height}"])
        filters.extend([f"fps={fps}", "setsar=1"])
        for effect in clip.get("effects", []):
            filters.append(EFFECT_FILTERS[effect])
        filters.extend(_animation_filters(clip.get("animation", {}), width, height, fps,
                                          float(clip["duration"])))
        filters.extend(["format=yuv420p", "settb=AVTB"])
        graph.append(f"[{idx}:v]{','.join(filters)}[v{index}]")
        clip_labels.append(f"v{index}")

    elapsed = float(clip_inputs[0]["duration"])
    current = clip_labels[0]
    for index in range(1, len(clip_inputs)):
        clip = clip_inputs[index]
        transition = clip.get("transition") or {"type": "fade", "duration": 0}
        duration = float(transition.get("duration", 0))
        kind = transition.get("type", "fade")
        label = f"vx{index}"
        if duration > 0:
            if kind not in TRANSITIONS:
                raise ValueError(f"Unsupported transition: {kind}")
            graph.append(f"[{current}][{clip_labels[index]}]xfade=transition={kind}:duration={duration}:offset={elapsed-duration}[{label}]")
            elapsed += float(clip["duration"]) - duration
        else:
            graph.append(f"[{current}][{clip_labels[index]}]concat=n=2:v=1:a=0[{label}]")
            elapsed += float(clip["duration"])
        current = label

    for index, layer in enumerate(overlay_inputs):
        idx, start = layer["input"], float(layer.get("start", 0))
        duration, end = float(layer["duration"]), min(total_duration, start + float(layer["duration"]))
        width_arg = int(layer["width"]) if layer.get("width") is not None else -1
        height_arg = int(layer["height"]) if layer.get("height") is not None else -1
        filters = [f"trim=start={layer.get('source_start', 0)}:duration={duration}", "setpts=PTS-STARTPTS"]
        if width_arg > 0 or height_arg > 0:
            filters.append(f"scale={width_arg}:{height_arg}")
        filters.append("format=rgba")
        animation = layer.get("animation", "none")
        animation_duration = min(float(layer.get("animation_duration", 0.4)), duration / 2)
        if animation == "fade" and animation_duration > 0:
            filters.extend([f"fade=t=in:st=0:d={animation_duration}:alpha=1",
                            f"fade=t=out:st={max(0, duration-animation_duration)}:d={animation_duration}:alpha=1"])
        opacity = float(layer.get("opacity", 1))
        if opacity < 1:
            filters.append(f"colorchannelmixer=aa={opacity}")
        filters.append(f"setpts=PTS-STARTPTS+{start}/TB")
        label = f"ov{index}"
        graph.append(f"[{idx}:v]{','.join(filters)}[{label}]")
        x, y = _overlay_position(layer)
        if animation in ("slide_left", "slide_right") and animation_duration > 0:
            direction = "+" if animation == "slide_left" else "-"
            x = f"if(lt(t,{start+animation_duration:.6f}),({x}){direction}({start+animation_duration:.6f}-t)*160,({x}))"
        if animation in ("slide_up", "slide_down") and animation_duration > 0:
            direction = "+" if animation == "slide_up" else "-"
            y = f"if(lt(t,{start+animation_duration:.6f}),({y}){direction}({start+animation_duration:.6f}-t)*120,({y}))"
        out_label = f"vo{index}"
        graph.append(f"[{current}][{label}]overlay=x='{x}':y='{y}':eof_action=pass:repeatlast=0:enable='between(t,{start:.6f},{end:.6f})'[{out_label}]")
        current = out_label

    for index, title in enumerate(project.get("titles", [])):
        text_path = text_dir / f"title-{index:03d}.txt"
        text_path.write_text(title["text"], encoding="utf-8")
        label = f"vt{index}"
        graph.append(f"[{current}]{_title_filter(title, text_path, width, height, total_duration, base)}[{label}]")
        current = label

    if project.get("captions"):
        label = "vcaptions"
        graph.append(f"[{current}]{_caption_filter(project['captions'], base)}[{label}]")
        current = label

    audio_labels: list[tuple[str, dict[str, Any]]] = []
    for index, track in enumerate(audio_inputs):
        idx = track["input"]
        start = float(track.get("start", 0))
        length = float(track.get("duration", max(0.001, total_duration - start)))
        source_start = float(track.get("source_start", 0))
        length = min(length, max(0.001, total_duration - start))
        fade_in = min(float(track.get("fade_in", 0)), length / 2)
        fade_out = min(float(track.get("fade_out", 0)), length / 2)
        filters = [f"atrim=start={source_start}:duration={length}", "asetpts=PTS-STARTPTS",
                   "aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo",
                   f"volume={float(track.get('volume', 1))}"]
        if fade_in > 0:
            filters.append(f"afade=t=in:st=0:d={fade_in}")
        if fade_out > 0:
            filters.append(f"afade=t=out:st={max(0, length-fade_out)}:d={fade_out}")
        delay = int(start * 1000)
        if delay:
            filters.append(f"adelay={delay}|{delay}")
        label = f"a{index}"
        graph.append(f"[{idx}:a]{','.join(filters)}[{label}]")
        audio_labels.append((label, track))

    audio_out: str | None = None
    if audio_labels:
        voice_labels: list[str] = []
        main_voice_labels: dict[str, str] = {}
        wants_ducking = any(track.get("role") == "music" and track.get("ducking", False)
                            for _, track in audio_labels)
        if wants_ducking:
            for index, (label, track) in enumerate(audio_labels):
                if track.get("role") in ("voice", "narration"):
                    main_label, side_label = f"amain{index}", f"aside{index}"
                    graph.append(f"[{label}]asplit=2[{main_label}][{side_label}]")
                    main_voice_labels[label] = main_label
                    voice_labels.append(side_label)
        sidechain_label = None
        if voice_labels:
            sidechain_label = "avoice"
            graph.append("".join(f"[{label}]" for label in voice_labels)
                         + f"amix=inputs={len(voice_labels)}:duration=longest:normalize=0[{sidechain_label}]")
        mixed_labels: list[str] = []
        for index, (label, track) in enumerate(audio_labels):
            if track.get("role") in ("voice", "narration"):
                mixed_labels.append(main_voice_labels.get(label, label))
            elif sidechain_label and track.get("ducking", False) and track.get("role") == "music":
                ducked = f"aduck{index}"
                graph.append(f"[{label}][{sidechain_label}]sidechaincompress=threshold=0.035:ratio=8:attack=20:release=350[{ducked}]")
                mixed_labels.append(ducked)
            else:
                mixed_labels.append(label)
        graph.append("".join(f"[{label}]" for label in mixed_labels)
                     + f"amix=inputs={len(mixed_labels)}:duration=longest:normalize=0:dropout_transition=2,alimiter=limit=0.95,atrim=duration={total_duration}[aout]")
        audio_out = "aout"
    return ";".join(graph), current, audio_out is not None


def _run_ffmpeg(command: list[str], expected_duration: float, timeout: float,
                progress: Callable[[dict[str, Any]], None] | None,
                log_path: Path) -> None:
    stderr_tail: list[str] = []
    start_time = time.monotonic()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as log_file:
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       text=True, encoding="utf-8", errors="replace", bufsize=1)
        except FileNotFoundError as exc:
            raise RenderError("FFmpeg executable was not found.", kind="missing_tool") from exc

        def drain_stderr() -> None:
            assert process.stderr is not None
            for line in process.stderr:
                log_file.write(line)
                log_file.flush()
                stderr_tail.append(line.rstrip())
                if len(stderr_tail) > 120:
                    del stderr_tail[:40]

        reader = threading.Thread(target=drain_stderr, name="ffmpeg-stderr", daemon=True)
        reader.start()
        values: dict[str, str] = {}
        try:
            assert process.stdout is not None
            for line in process.stdout:
                if timeout > 0 and time.monotonic() - start_time > timeout:
                    process.terminate()
                    raise RenderError(f"Render timed out after {timeout:g}s.", kind="timeout", log=str(log_path))
                if "=" not in line:
                    continue
                key, value = line.rstrip().split("=", 1)
                values[key] = value
                if key == "progress" and progress:
                    raw_time = values.get("out_time_us", values.get("out_time_ms", "0"))
                    try:
                        seconds = int(raw_time) / 1_000_000
                    except ValueError:
                        seconds = 0.0
                    progress({"event": "progress", "seconds": round(seconds, 3),
                              "duration_seconds": round(expected_duration, 3),
                              "fraction": min(1.0, seconds / expected_duration) if expected_duration else 1.0,
                              "state": value})
            return_code = process.wait(timeout=max(1, timeout) if timeout > 0 else None)
        except Exception:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
            raise
        finally:
            reader.join(timeout=3)
        if return_code:
            details = "\n".join(stderr_tail[-30:])[-4000:] or f"FFmpeg exited with code {return_code}."
            raise RenderError(details, kind="ffmpeg_failed", log=str(log_path))


def render_project(project_path: str | Path, output_override: str | Path | None = None,
                   quality: str = "1080p", overwrite: bool = False,
                   profile: str | None = None, timeout: float = 1800,
                   progress: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    project_file = Path(project_path).expanduser().resolve()
    project = load_project(project_file)
    errors = validate_project(project, project_dir=project_file.parent, check_files=True)
    if errors:
        raise ValueError("\n".join(errors))
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RenderError("FFmpeg and FFprobe must be installed and on PATH.", kind="missing_tool")
    if quality not in QUALITY:
        raise ValueError(f"Unknown quality {quality!r}; choose {', '.join(QUALITY)}.")
    if profile is not None and profile not in EXPORT_PRESETS:
        raise ValueError(f"Unknown export profile {profile!r}; choose {', '.join(EXPORT_PRESETS)}.")

    settings = dict(project["settings"])
    if profile:
        settings.update(EXPORT_PRESETS[profile])
    render_project_data = dict(project)
    render_project_data["settings"] = settings
    timeline_duration, _ = _timeline(render_project_data["clips"])
    base = project_file.parent
    configured_output = output_override or project.get("output", {}).get("filename", "final.mp4")
    output = Path(configured_output).expanduser()
    if not output.is_absolute():
        output = base / output
    output = output.resolve()
    source_paths = []
    for collection in (project["clips"], project.get("overlays", []), project.get("audio", [])):
        for item in collection:
            source = item.get("source")
            if isinstance(source, str):
                path = Path(source).expanduser()
                source_paths.append(path.resolve() if path.is_absolute() else (base / path).resolve())
    if output in source_paths:
        raise ValueError("Output path must not overwrite a source media file.")
    if output.exists() and not overwrite:
        raise FileExistsError(f"{output} exists; use --overwrite to replace it after successful verification.")
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_output = output.with_name(f".{output.stem}.{uuid.uuid4().hex}.partial{output.suffix or '.mp4'}")
    log_path = output.parent / "logs" / f"render-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}.log"
    width, height, fps = int(settings["width"]), int(settings["height"]), float(settings["fps"])
    fit = settings.get("fit", "crop")
    if fit not in ("crop", "pad"):
        raise ValueError("settings.fit must be 'crop' or 'pad'.")

    try:
        with tempfile.TemporaryDirectory(prefix="hvnixo-motion-") as temp_dir:
            input_args, clip_inputs, overlay_inputs, audio_inputs = _prepare_inputs(
                render_project_data, base, settings, timeline_duration)
            filter_graph, video_label, has_audio = _build_filter_graph(
                render_project_data, base, clip_inputs, overlay_inputs, audio_inputs,
                Path(temp_dir), timeline_duration)
            command = [shutil.which("ffmpeg") or "ffmpeg", "-hide_banner", "-nostdin",
                       "-loglevel", "warning", "-y", *input_args,
                       "-filter_complex", filter_graph, "-map", f"[{video_label}]"]
            if has_audio:
                command.extend(["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"])
            else:
                command.append("-an")
            command.extend(["-c:v", "libx264", "-preset", "medium", "-crf", QUALITY[quality],
                            "-pix_fmt", "yuv420p", "-r", str(fps), "-movflags", "+faststart",
                            "-t", f"{timeline_duration:.6f}", "-progress", "pipe:1",
                            "-stats_period", "0.5", str(temp_output)])
            _run_ffmpeg(command, timeline_duration, timeout, progress, log_path)

        if not temp_output.is_file() or temp_output.stat().st_size < 1024:
            raise RenderError("FFmpeg exited successfully but output is missing or too small.",
                              kind="invalid_output", log=str(log_path))
        probe = ffprobe_json(temp_output, timeout=60)
        format_info = probe.get("format", {})
        streams = probe.get("streams", [])
        video = next((item for item in streams if item.get("codec_type") == "video"), None)
        if not video:
            raise RenderError("Rendered file has no video stream.", kind="invalid_output", log=str(log_path))
        actual_duration = float(format_info.get("duration", 0))
        expected_error = max(0.12, 2.0 / fps)
        if abs(actual_duration - timeline_duration) > expected_error:
            raise RenderError(
                f"Rendered duration mismatch: expected {timeline_duration:.3f}s, got {actual_duration:.3f}s.",
                kind="verification_failed", log=str(log_path))
        if int(video.get("width", 0)) != width or int(video.get("height", 0)) != height:
            raise RenderError("Rendered dimensions do not match the selected project/profile.",
                              kind="verification_failed", log=str(log_path))
        os.replace(temp_output, output)
        return {
            "status": "completed", "verified": True, "output": str(output),
            "size_bytes": output.stat().st_size, "duration_seconds": round(actual_duration, 3),
            "expected_duration_seconds": round(timeline_duration, 3),
            "width": width, "height": height, "fps": fps,
            "video_codec": video.get("codec_name"),
            "audio_codec": next((item.get("codec_name") for item in streams
                                  if item.get("codec_type") == "audio"), None),
            "clips": len(project["clips"]), "overlays": len(project.get("overlays", [])),
            "titles": len(project.get("titles", [])), "audio_tracks": len(project.get("audio", [])),
            "profile": profile, "quality": quality, "render_log": str(log_path),
        }
    except Exception:
        try:
            temp_output.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def inspect_project_media(project_path: str | Path) -> dict[str, Any]:
    project_file = Path(project_path).expanduser().resolve()
    project = load_project(project_file)
    errors = validate_project(project, project_dir=project_file.parent, check_files=True)
    if errors:
        return {"ok": False, "errors": errors, "media": []}
    items = []
    for collection_name in ("clips", "overlays", "audio"):
        for index, item in enumerate(project.get(collection_name, [])):
            source = item.get("source")
            if isinstance(source, dict):
                continue
            path = Path(source).expanduser()
            if not path.is_absolute():
                path = project_file.parent / path
            info = inspect_media(path)
            items.append({"role": collection_name, "index": index, **info})
    return {"ok": True, "project": str(project_file), "media": items}
