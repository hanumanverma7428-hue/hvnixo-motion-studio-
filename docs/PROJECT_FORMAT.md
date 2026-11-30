# Project JSON schema v1
Root fields: schema_version=1, name, settings(width,height,fps), clips[], audio[], optional captions SRT path, output.filename.
Clip example:
```json
{"source":"media/shot.mp4","start":0,"duration":6,"effects":["documentary","film_grain"],"animation":{"type":"zoom_in"},"transition":{"type":"fade","duration":0.8}}
```
Clip start is source in-point. Transition belongs to incoming clip. Transitions: fade, wipeleft, wiperight, slideleft, slideright, circleopen, dissolve.
Effects: vintage, black_white, cinematic, warm, cool, documentary, soft, sharpen, film_grain.
Animations: none, zoom_in, zoom_out, pan_left, pan_right, shake.
Audio example: {"source":"media/voiceover.wav","start":0,"volume":1.0}. Captions use SRT.
