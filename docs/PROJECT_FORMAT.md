# Project JSON schema v1

The project file is UTF-8 JSON. Schema version 1 remains supported. Paths may be absolute or relative to the directory containing `project.json`. Rendering validates referenced media with FFprobe before it starts.

## Root fields

| Field | Type | Required | Description |
|---|---|---:|---|
| `schema_version` | integer | yes | Must be `1`. |
| `name` | string | recommended | Human-readable project name. |
| `settings` | object | yes | Canvas size, frame rate, background and fit mode. |
| `clips` | array | yes | Ordered video, image or generated-color scenes. Must not be empty. |
| `overlays` | array | no | Timed image/video layers such as archival photos and maps. |
| `titles` | array | no | Timed text, title cards, labels and lower thirds. |
| `audio` | array | no | Narration, music and effects tracks. |
| `captions` | path/object/null | no | SRT captions and optional subtitle style. |
| `output` | object | no | Output filename. Defaults to `final.mp4`. |

## Settings

```json
{"width": 1920, "height": 1080, "fps": 30, "background": "#07101C", "fit": "crop"}
```

Width and height must be even integers from 16 to 16384. FPS is from 1 to 120. `fit` is `crop` (fills the canvas) or `pad` (preserves the whole image and fills the remainder with `background`). `background` accepts a named color or `#RRGGBB`/`#RRGGBBAA`.

## Clips

```json
{
  "source": "media/archival-map.png",
  "start": 0,
  "duration": 8,
  "effects": ["documentary", "film_grain"],
  "animation": {"type": "zoom_in"},
  "transition": {"type": "fade", "duration": 0.7}
}
```

`start` is the source in-point; `duration` is the scene length. Still images are looped for that scene. A generated color card can use `"source": {"type":"color","color":"#07101C"}`. Add a timed title over it for an intro or outro.

Effects: `vintage`, `black_white`, `cinematic`, `warm`, `cool`, `documentary`, `soft`, `sharpen`, `film_grain`, `sepia`, `vignette`, `letterbox`.

Transitions belong to the incoming clip. Supported values include `fade`, wipes, slides, `circleopen`, `circleclose`, `dissolve`, `pixelize`, `radial` and `smoothleft`/`smoothright`. A zero duration means a straight cut. The overlap must be shorter than both neighboring scenes.

Animations: `none`, `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `shake`, or keyframes:

```json
{"type":"keyframes","keyframes":[
  {"t":0,"zoom":1.0,"x":0.5,"y":0.5},
  {"t":6,"zoom":1.25,"x":0.7,"y":0.4}
]}
```

Keyframe time is in seconds within the clip; zoom is 1..2 and normalized x/y are 0..1. Use supplied map/archival assets; the engine does not generate geography or historical labels.

## Overlays

```json
{
  "source":"media/map-route.png", "start":4, "duration":6,
  "position":"top_right", "width":640, "opacity":0.92, "animation":"fade"
}
```

Source may be a still image or video. Set `x`/`y` for pixel placement, or use `position`: `top_left`, `top_right`, `bottom_left`, `bottom_right`, `center`. Set width and/or height to resize while preserving aspect ratio. `source_start` chooses the source in-point; video overlays are trimmed to `duration`. `animation` can be `fade`, `slide_left`, `slide_right`, `slide_up` or `slide_down`; `animation_duration` defaults to 0.4 seconds.

## Titles and lower thirds

```json
{
  "text":"A date or location label", "start":1, "duration":4,
  "position":"lower_third", "font_size":54, "color":"#FFFFFF",
  "box":true, "box_color":"#07101CCC", "animation":"slide_up",
  "font_file":"media/SourceSans.ttf"
}
```

Positions: `top`, `center`, `bottom`, `lower_third`, `top_left`, `top_right`, `bottom_left`, `bottom_right`. Text animations: `none`, `fade`, `slide_up`, `slide_left`. Text is written to a private temporary text file so punctuation and user copy do not become filter syntax. The temporary file is removed after render.

## Audio

```json
[
  {"source":"media/narration.wav","start":0,"duration":18,"volume":1.0,
   "fade_in":0.15,"fade_out":0.4,"role":"voice"},
  {"source":"media/music.wav","start":0,"duration":18,"volume":0.2,
   "fade_in":1,"fade_out":2,"role":"music","ducking":true,"loop":true}
]
```

`start` offsets the track on the project timeline; `source_start` selects its source in-point; `duration` limits playback. Roles may be `voice`, `narration`, `music`, `sfx`, or omitted. A music track with `ducking:true` is compressed under voice/narration tracks when present. Tracks are mixed to stereo, limited to reduce clipping, and trimmed to the video timeline. Original clip audio is not included; add it explicitly as an audio track if needed.

## Captions

Use an SRT path, or:

```json
{
  "source":"captions.srt",
  "style":{"font_name":"DejaVu Sans","font_size":38,"primary_color":"#FFFFFF",
            "outline_color":"#000000","outline":2,"shadow":1,"margin_v":120,"alignment":2}
}
```

Colors are `#RRGGBB` or `#RRGGBBAA`. Alignment uses ASS values 1..9. The engine renders the supplied caption text as-is and does not transcribe or correct it.

## Complete minimal example

```json
{
  "schema_version": 1,
  "name": "ancient-world-episode",
  "settings": {"width": 1920, "height": 1080, "fps": 30, "fit": "pad", "background": "#080E18"},
  "clips": [
    {"source":{"type":"color","color":"#080E18"},"duration":3,
     "effects":["vignette"]},
    {"source":"media/verified-map.png","duration":8,"effects":["documentary"],
     "animation":{"type":"keyframes","keyframes":[{"t":0,"zoom":1,"x":0.5,"y":0.5},{"t":7,"zoom":1.12,"x":0.58,"y":0.48}]},
     "transition":{"type":"dissolve","duration":0.8}}
  ],
  "overlays":[{"source":"media/route-overlay.png","start":3.8,"duration":6,"position":"top_right","width":520}],
  "titles":[{"text":"Ancient World","start":0.3,"duration":2.3,"position":"center","font_size":72},
             {"text":"Map labels follow the cited source","start":4,"duration":5,"position":"lower_third","font_size":36,"animation":"fade"}],
  "audio":[{"source":"media/narration.wav","duration":10,"role":"voice","volume":1}],
  "captions":{"source":"captions.srt","style":{"font_size":36,"alignment":2}},
  "output":{"filename":"exports/episode.mp4"}
}
```

Historical claims/map labels must be verified and sourced before rendering or publication.
