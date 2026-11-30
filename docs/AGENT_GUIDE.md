# Agent Guide
Install Python 3.10+, FFmpeg and FFprobe. Run `python -m pip install -e .`, then `hvnixo doctor`.
Workflow: create project with `hvnixo init NAME --output work`; put licensed assets in its media folder; edit project.json; run `hvnixo presets`; apply a preset; validate; render.
Use `hvnixo render PROJECT --quality 1080p`. Verify exit code and output file size before reporting success.
Preserve source files. Never invent historical facts, dates, quotes or citations. Use licensed, public-domain or user-provided media only. Report unsupported effects rather than silently substituting.
This MVP supports sequential clips, FFmpeg transitions, listed color effects, simple zoom/pan/shake, audio layers and SRT captions. No GUI, stock search, AI voice, auto transcription, tracking, advanced compositing or cloud renderer yet.
