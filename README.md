# HVNIXO Motion Studio

Agent-first JSON/FFmpeg video production engine focused on historical and documentary videos. No Android app, editor GUI or paid runtime dependency.

## Quick start

Install Python 3.10+, FFmpeg/FFprobe with `libx264`, `drawtext`, `overlay`, `xfade`, `subtitles` and `sidechaincompress`, then:

```sh
python -m pip install -e '.[test]'
hvnixo doctor --json
hvnixo init my-documentary --output work
# Add licensed/user-provided media and edit work/my-documentary/project.json.
hvnixo validate work/my-documentary/project.json --check-media --json
hvnixo render work/my-documentary/project.json --profile youtube --quality 1080p --progress --json
```

Run `hvnixo --help` for commands. `--json` returns machine-readable results; `--progress` emits JSONL to stderr. A successful render is FFprobe-verified and atomically moved into place. See [README_AGENT.md](README_AGENT.md), [Agent Guide](docs/AGENT_GUIDE.md) and [Project Format](docs/PROJECT_FORMAT.md).

## Included engine features

- FFmpeg timeline rendering with transitions, documentary color effects, film grain, vignette, letterbox, keyframed zoom/pan and shake.
- Animated image/video overlays for maps and archival assets, animated titles/lower thirds, and styled SRT subtitles.
- Narration/music/SFX mixing, offsets, volume, fades, optional sidechain music ducking.
- YouTube, Shorts and square output profiles; crop/pad fit modes.
- FFprobe media inspection, JSON CLI, media-aware validation, progress, logs and output verification.
- Reusable ancient-world, archaeology, historical-biography, battlefield, historical-documentary, cinematic and archival-war presets.

Historical facts, quotations, dates, maps and sources must be supplied and checked by the content author. The renderer does not research, verify or invent them. Use licensed/public-domain/user-provided media.

## Tests

```sh
python -m pip install -e '.[test]'
python -m pytest -q
```

The integration suite creates short sample image/audio assets and renders a small documentary scene when FFmpeg is available. Optional card/narration generation dependencies: `python -m pip install -e '.[documentary]'`.
