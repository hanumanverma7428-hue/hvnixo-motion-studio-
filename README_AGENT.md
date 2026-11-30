# HVNIXO Motion Studio — Agent Engine

An agent-first, JSON-configured FFmpeg editing engine for documentary videos. It renders source media into verified H.264/AAC deliverables; it does not create an Android app or a manual editing GUI.

## Install

Requirements: Python 3.10+, FFmpeg with `libx264`, `drawtext`, `overlay`, `xfade`, `subtitles`/libass and `sidechaincompress`, plus FFprobe. Check the local build with:

```sh
python -m pip install -e '.[test]'
hvnixo doctor --json
```

The renderer itself uses only the Python standard library. The `documentary` extra installs Pillow and `edge-tts` for the optional card-and-narration example; TTS needs network access when it is first generated.

## Agent workflow

```sh
hvnixo init ancient-city --output work
# copy licensed or user-provided footage, maps, music and captions into work/ancient-city/media
# edit work/ancient-city/project.json
hvnixo validate work/ancient-city/project.json --check-media --json
hvnixo inspect work/ancient-city/project.json --json
hvnixo presets --json
hvnixo apply-preset work/ancient-city/project.json historical_documentary
hvnixo render work/ancient-city/project.json --profile youtube --quality 1080p --progress --json
```

`--progress` writes JSON Lines events to stderr. With `--json`, stdout contains one final machine-readable result object. Exit code `0` means success; `1` means the request/render failed; `2` means a CLI or environment error. A render is reported as completed only after FFprobe confirms the output file, dimensions and duration.

## Project model

Schema version 1 stays backward compatible. A project has ordered `clips`, optional image/video `overlays`, timed `titles`, external `audio` tracks, optional SRT captions, render settings and output filename. See [docs/PROJECT_FORMAT.md](docs/PROJECT_FORMAT.md) for the field reference and complete example.

Supported rendering features:

- Sequential video, still-image and generated solid-color scenes.
- Crossfades and FFmpeg wipe/slide/dissolve transitions.
- Documentary color looks, sepia, monochrome, vignette, grain, sharpening and letterbox effects.
- Zoom, pan, shake and time-based keyframed zoom/pan.
- Timed image/video overlays for archival photos, maps, diagrams and source cards.
- Animated titles, lower thirds, styled SRT captions and intro/outro cards built from color clips plus titles.
- Multiple narration/music/SFX tracks, start offsets, volume, fades and optional music ducking under narration.
- Crop or pad framing, custom project dimensions, and `youtube`, `shorts`, `square` export profiles.
- Per-render progress events, FFmpeg logs, a temporary output, atomic final replacement and FFprobe verification.

Historical facts, dates, quotations, map labels and citations must be supplied and checked by the calling agent/editor. The engine only renders the project data; it does not research or invent factual content. Use public-domain, licensed, or user-provided media, and cite sources in project titles/captions or the accompanying description.

## CLI reference

```text
hvnixo doctor [--json]
hvnixo init NAME [--output DIR] [--json]
hvnixo validate PROJECT [--check-media] [--json]
hvnixo inspect PROJECT [--json]
hvnixo inspect-media MEDIA [--json]
hvnixo presets [--json]
hvnixo apply-preset PROJECT PRESET [--json]
hvnixo render PROJECT [--output FILE] [--quality draft|1080p|4k]
                 [--profile youtube|shorts|square] [--overwrite]
                 [--timeout SECONDS] [--progress] [--json]
```

`--overwrite` replaces an existing render only after its new render has passed verification. Source files cannot be used as the output path. Failed renders keep any old output and remove the temporary partial file. A log is saved beside the output in `logs/`.

## Examples and tests

```sh
hvnixo validate examples/project.json --check-media --json
python -m pytest -q
```

`examples/project.json` is a format sample and refers to media that is not bundled. `examples/automated_doc.py` demonstrates card generation and narration; install the `documentary` extra and provide verified scene copy before running it.

## Current limitations

- No automatic historical research, map data, source checking, transcription, stock-media search, motion tracking, AI voice generation inside the core engine, GPU-specific tuning, or cloud rendering.
- Map animation is done with supplied image/video layers and the existing keyframe camera controls; there is no GIS route or battle simulation generator.
- The engine does not include original footage, music, fonts or historical claims.
- FFmpeg filter availability varies by build. `hvnixo doctor --json` reports required filters/encoders before a render.
