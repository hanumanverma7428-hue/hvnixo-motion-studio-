"""FFprobe helpers used by validation, inspection and post-render verification."""
from __future__ import annotations

import json
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any


class MediaError(RuntimeError):
    pass


def ffprobe_json(path: str | Path, timeout: float = 30) -> dict[str, Any]:
    executable = shutil.which("ffprobe")
    if not executable:
        raise MediaError("ffprobe was not found on PATH")
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Media file not found: {source}")
    command = [executable, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(source)]
    try:
        completed = subprocess.run(command, capture_output=True, text=True,
                                   timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise MediaError(f"ffprobe timed out after {timeout:g}s") from exc
    if completed.returncode:
        detail = (completed.stderr or "ffprobe failed").strip().splitlines()
        raise MediaError(detail[-1][:500] if detail else "ffprobe failed")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise MediaError("ffprobe returned invalid JSON") from exc


def inspect_media(path: str | Path, timeout: float = 30) -> dict[str, Any]:
    source = Path(path).expanduser().resolve()
    raw = ffprobe_json(source, timeout=timeout)
    streams = []
    for stream in raw.get("streams", []):
        item: dict[str, Any] = {
            "index": stream.get("index"),
            "type": stream.get("codec_type"),
            "codec": stream.get("codec_name"),
        }
        if stream.get("codec_type") == "video":
            item.update({"width": stream.get("width"), "height": stream.get("height"),
                         "fps": _rate(stream.get("avg_frame_rate") or stream.get("r_frame_rate")),
                         "pixel_format": stream.get("pix_fmt")})
        if stream.get("codec_type") == "audio":
            item.update({"sample_rate": _as_int(stream.get("sample_rate")),
                         "channels": stream.get("channels"), "layout": stream.get("channel_layout")})
        streams.append(item)
    fmt = raw.get("format", {})
    try:
        duration = float(fmt.get("duration"))
    except (TypeError, ValueError):
        duration = None
    try:
        size_bytes = int(fmt.get("size"))
    except (TypeError, ValueError):
        size_bytes = source.stat().st_size
    return {
        "path": str(source),
        "format": fmt.get("format_name"),
        "duration_seconds": duration,
        "size_bytes": size_bytes,
        "streams": streams,
        "has_video": any(s["type"] == "video" for s in streams),
        "has_audio": any(s["type"] == "audio" for s in streams),
    }


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _rate(value: Any) -> float | None:
    if not isinstance(value, str) or value in ("", "0/0"):
        return None
    try:
        rate = float(Fraction(value))
        return round(rate, 6) if rate > 0 else None
    except (ValueError, ZeroDivisionError):
        return None
