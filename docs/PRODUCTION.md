# Automated documentary production with the engine

Prepared 2026-11-30. Engine: `hvnixo-motion-studio` v0.1.0 (MIT), installed editable at
`~/projects/hvnixo-motion-studio`. No APK, no GUI, no cloud renderer.

## Verified setup

```
python3 -m pip install -e .      -> installed, no dependencies
hvnixo doctor                    -> ffmpeg: present, ffprobe: present, exit 0
python3 -m pytest -q tests/      -> 10 tests pass, including generated-media render checks
hvnixo presets                   -> documentary presets listed
hvnixo init / validate           -> working (empty project correctly rejected)
```

The engine now supports keyframed camera motion, image/video overlays, animated titles,
styled SRT captions, multiple mixed audio tracks with fades/ducking, output profiles, JSON
results, progress logs and output verification. It still does not research historical facts,
generate source maps, transcribe narration, search stock media or track subjects. Use
`examples/automated_doc.py` for optional TTS/card generation with creator-supplied, sourced copy.

## Reusable driver

`examples/automated_doc.py` exposes `build(scenes, workdir, preset_id, clip_seconds)`.
Each scene is `{"h": headline, "b": "lines|separated", "n": spoken line, "src": source credit}`.
It generates original 1920x1080 cards, cached `en-US-AndrewMultilingualNeural` TTS, an SRT
from the real spoken lines, applies a preset, validates, renders at 1080p and **verifies**
that the output exists and the measured duration matches.

Usage:
```
cd ~/projects/hvnixo-motion-studio
python3 examples/automated_doc.py --output work/<name>
```

## Render verification

The upgraded renderer writes to a temporary file, checks size, streams, dimensions and
duration with FFprobe, then atomically moves it to the final path. On failure, an existing
output remains in place and the render log is returned with the structured error. The
integration test creates sample media and exercises transitions, titles, overlays, captions,
audio mixing and the verified render path.

## Content rules for this channel

- One high-trust source per factual line, with date; label vendor claims as claims.
- Never invent a number, quote, name or citation.
- Source credit on screen wherever a fact is shown; full links in the description.
- Original or licensed media only. Captions in English, US audience.
- Check YouTube's current AI/synthetic-content policy before the first upload.
