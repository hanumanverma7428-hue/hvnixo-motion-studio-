#!/usr/bin/env python3
"""Reusable automated-documentary driver for hvnixo-motion-studio.

Takes verified scene copy (headline, subline, spoken line) and builds an engine
project with generated title cards, TTS voice tracks and SRT captions, then
validates, applies a preset, renders and VERIFIES the output file.

No APK, no GUI, no stock media, no invented facts. All source claims come from
the caller; this script does not originate factual content.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import edge_tts

from hvnixo.engine.project import new_project, validate_project, apply_preset
from hvnixo.engine.presets import load_preset
from hvnixo.engine.renderer import render_project

VOICE = "en-US-AndrewMultilingualNeural"
W, H = 1920, 1080
BG = (7, 14, 26)
CYAN = (56, 189, 248)
INK = (232, 242, 255)
MUTED = (132, 158, 190)


def f(sz, mono=False):
    configured = os.environ.get("HVNIXO_MONO_FONT" if mono else "HVNIXO_SANS_FONT")
    names = ([configured] if configured else []) + ([
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/data/user/0/ai.antigem/files/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf",
        "DejaVuSansMono-Bold.ttf",
    ] if mono else [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/data/user/0/ai.antigem/files/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "DejaVuSans-Bold.ttf",
    ])
    for name in names:
        try:
            return ImageFont.truetype(name, sz)
        except OSError:
            continue
    raise RuntimeError("No usable font found; install DejaVu Sans or set HVNIXO_SANS_FONT/HVNIXO_MONO_FONT.")


def card(headline, subline, source, path):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    for x in range(0, W, 80):
        d.line((x, 0, x, H), fill=(16, 30, 50))
    for y in range(0, H, 80):
        d.line((0, y, W, y), fill=(16, 30, 50))
    d.rectangle((0, 0, W, 8), fill=CYAN)
    d.text((100, 56), "HVNIXO", font=f(32), fill=CYAN)
    d.text((250, 62), "/ DOCUMENTARY DEMO", font=f(22, True), fill=MUTED)
    title_font = f(90)
    title_lines = _wrap(d, headline, title_font, W - 200)
    for line_index, line in enumerate(title_lines[:2]):
        d.text((100, 250 + line_index * 100), line, font=title_font, fill=INK)
    d.rectangle((100, 400, 300, 410), fill=CYAN)
    yy = 470 if len(title_lines) == 1 else 560
    body_font = f(40, True)
    for line in [ln.strip() for ln in subline.split("|")][:3]:
        for wrapped in _wrap(d, line, body_font, W - 200):
            d.text((100, yy), wrapped, font=body_font, fill=INK)
            yy += 62
    # keep the source line well above the burned-in captions at the bottom
    d.rectangle((100, H - 290, W - 100, H - 288), fill=(32, 60, 96))
    d.text((100, H - 260), source, font=f(24, True), fill=(120, 148, 180))
    im.save(path)


def _wrap(draw, text, font, max_width):
    words = str(text).split()
    lines, current = [], ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [""]


def tts(text, path):
    if path.exists() and path.stat().st_size > 1500:
        return
    for a in range(14):
        try:
            asyncio.run(edge_tts.Communicate(text, VOICE, rate="+0%", pitch="+0Hz").save(str(path)))
            if path.exists() and path.stat().st_size > 1500:
                return
        except Exception:
            pass
        time.sleep(2 + (a % 3))
    raise SystemExit(f"TTS failed: {path}")


def secs(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                 "format=duration", "-of", "default=nw=1:nk=1", str(p)],
                                capture_output=True, text=True, check=True, timeout=30).stdout.strip())


def build(scenes, workdir, preset_id="cinematic", clip_seconds=9.0):
    if not scenes:
        raise ValueError("At least one sourced scene is required.")
    if clip_seconds <= 0:
        raise ValueError("clip_seconds must be greater than zero.")
    for index, scene in enumerate(scenes):
        missing = [key for key in ("h", "b", "n", "src") if not isinstance(scene.get(key), str) or not scene[key].strip()]
        if missing:
            raise ValueError(f"scenes[{index}] is missing non-empty text fields: {', '.join(missing)}")
    base = Path(workdir).resolve()
    media = base / "media"
    media.mkdir(parents=True, exist_ok=True)

    voices, starts = [], []
    for i, sc in enumerate(scenes):
        card(sc["h"], sc["b"], sc["src"], media / f"card_{i:02d}.png")
        vp = media / f"voice_{i:02d}.mp3"
        tts(sc["n"], vp)
        voices.append(vp)
        starts.append(i * clip_seconds)

    # SRT from real spoken lines, one cue per clip
    cues = []
    for i, sc in enumerate(scenes):
        a, b = starts[i], starts[i] + clip_seconds - 0.5
        cues.append(f"{i+1}\n{int(a//3600):02d}:{int(a%3600//60):02d}:{a%60:06.3f} --> "
                    f"{int(b//3600):02d}:{int(b%3600//60):02d}:{b%60:06.3f}\n{sc['n']}\n")
    srtp = base / "captions.srt"
    srtp.write_text("\n".join(cues), encoding="utf-8")

    project = new_project("hv_demo")
    project["settings"] = {"width": W, "height": H, "fps": 24, "background": "black"}
    project["clips"] = [
        {"source": f"media/card_{i:02d}.png", "start": 0, "duration": clip_seconds,
         "effects": [], "animation": {"type": "zoom_in"},
         "transition": {"type": "fade", "duration": 0.6} if i else {"type": "fade", "duration": 0}}
        for i in range(len(scenes))
    ]
    project["audio"] = [
        {"source": f"media/voice_{i:02d}.mp3", "start": starts[i], "volume": 1.0}
        for i in range(len(scenes))
    ]
    project["captions"] = "captions.srt"
    project["output"] = {"filename": "demo.mp4"}
    project = apply_preset(project, load_preset(preset_id))
    pp = base / "project.json"
    pp.write_text(json.dumps(project, indent=2), encoding="utf-8")

    errors = validate_project(project)
    if errors:
        raise SystemExit("Invalid project: " + "; ".join(errors))
    print("Project valid. Preset:", preset_id, flush=True)

    result = render_project(str(pp), overwrite=False)
    out = Path(result["output"])
    if not out.exists() or out.stat().st_size < 100_000:
        raise SystemExit("RENDER FAILED: output missing or too small")
    actual = secs(out)
    print(json.dumps({**result, "actual_duration": round(actual, 2),
                      "bytes": out.stat().st_size}, indent=2), flush=True)
    return out


DEMO = [
    dict(h="START WITH A SOURCE",
         b="Choose the question|Check the evidence|Keep the citation nearby",
         n="Start with a clear question and a source for every factual claim.",
         src="Editorial workflow · demo copy, not historical evidence"),
    dict(h="KEEP CLAIMS TRACEABLE",
         b="Dates need a source|Quotes need attribution|Maps need verified labels",
         n="Keep dates, quotations, and map labels tied to their citations.",
         src="Editorial workflow · demo copy, not historical evidence"),
    dict(h="THEN BUILD THE STORY",
         b="Verified scenes|Narration and captions|A measured final render",
         n="Then assemble the verified scenes, narration, and captions into a render.",
         src="Editorial workflow · demo copy, not historical evidence"),
]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default=None)
    a = ap.parse_args()
    out = build(DEMO, a.output or Path(__file__).resolve().parents[1] / "work" / "doc_demo")
    print("DEMO:", out)
