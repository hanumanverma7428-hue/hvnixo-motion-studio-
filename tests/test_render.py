import json
import shutil
import subprocess

import pytest

from hvnixo.engine.media import inspect_media
from hvnixo.engine.project import new_project
from hvnixo.engine.renderer import RenderError, render_project


pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="FFmpeg and FFprobe are required for the render integration test",
)


def _ffmpeg(*args):
    subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", *args],
                   check=True, capture_output=True, text=True, timeout=60)


def test_render_transitions_layers_titles_captions_and_mixed_audio(tmp_path):
    overlay = tmp_path / "map-overlay.png"
    voice = tmp_path / "voice.wav"
    music = tmp_path / "music.wav"
    _ffmpeg("-f", "lavfi", "-i", "color=c=red:s=48x48:d=0.1", "-frames:v", "1", str(overlay))
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000:duration=2", "-c:a", "pcm_s16le", str(voice))
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=140:sample_rate=48000:duration=2", "-c:a", "pcm_s16le", str(music))
    (tmp_path / "captions.srt").write_text(
        "1\n00:00:00,000 --> 00:00:01,500\nA generated documentary caption\n\n", encoding="utf-8")

    project = new_project("smoke-test")
    project["settings"].update({"width": 320, "height": 180, "fps": 12, "fit": "crop"})
    project["clips"] = [
        {"source": {"type": "color", "color": "#102030"}, "duration": 1.2,
         "effects": ["documentary", "sepia", "vignette"], "animation": {"type": "keyframes", "keyframes": [
             {"t": 0, "zoom": 1, "x": 0.5, "y": 0.5},
             {"t": 1.0, "zoom": 1.1, "x": 0.6, "y": 0.45},
         ]}},
        {"source": {"type": "color", "color": "#604020"}, "duration": 1.0,
         "transition": {"type": "fade", "duration": 0.2}},
    ]
    project["overlays"] = [{"source": str(overlay), "start": 0.3, "duration": 0.8,
                            "x": 8, "y": 8, "width": 48, "height": 48, "opacity": 0.7,
                            "animation": "fade"}]
    project["titles"] = [{"text": "HVNIXO TEST", "start": 0.1, "duration": 0.8,
                          "position": "lower_third", "font_size": 18, "box": True,
                          "animation": "fade"}]
    project["captions"] = {"source": "captions.srt", "style": {
        "font_name": "DejaVu Sans", "font_size": 16, "outline": 1,
        "primary_color": "#FFFFFF", "outline_color": "#000000", "alignment": 2,
    }}
    project["audio"] = [
        {"source": "voice.wav", "start": 0, "duration": 1.8, "volume": 0.2,
         "fade_in": 0.1, "fade_out": 0.2, "role": "voice"},
        {"source": "music.wav", "start": 0, "duration": 1.8, "volume": 0.1,
         "fade_in": 0.1, "fade_out": 0.2, "role": "music", "ducking": True},
    ]
    project["output"] = {"filename": "exports/final.mp4"}
    project_path = tmp_path / "project.json"
    project_path.write_text(json.dumps(project, indent=2), encoding="utf-8")

    progress = []
    result = render_project(project_path, quality="draft", timeout=120, progress=progress.append)

    assert result["status"] == "completed"
    assert result["verified"] is True
    assert result["width"] == 320 and result["height"] == 180
    assert abs(result["duration_seconds"] - 2.0) <= 0.12
    assert result["audio_codec"] == "aac"
    assert result["size_bytes"] > 1024
    assert progress and progress[-1]["state"] == "end"
    media = inspect_media(result["output"])
    assert media["has_video"] and media["has_audio"]


def test_failed_render_preserves_previous_output(tmp_path, monkeypatch):
    project = new_project("failure-recovery")
    project["settings"].update({"width": 320, "height": 180, "fps": 12})
    project["clips"] = [{"source": {"type": "color", "color": "#102030"}, "duration": 1}]
    project["output"] = {"filename": "final.mp4"}
    project_path = tmp_path / "project.json"
    project_path.write_text(json.dumps(project), encoding="utf-8")
    output = tmp_path / "final.mp4"
    output.write_bytes(b"keep this previous render")

    def fail_render(*_args, **_kwargs):
        raise RenderError("synthetic failure", kind="ffmpeg_failed")

    monkeypatch.setattr("hvnixo.engine.renderer._run_ffmpeg", fail_render)
    with pytest.raises(RenderError, match="synthetic failure"):
        render_project(project_path, overwrite=True, quality="draft")

    assert output.read_bytes() == b"keep this previous render"
    assert not list(tmp_path.glob(".*.partial.mp4"))


def test_shorts_profile_exports_vertical_video(tmp_path):
    project = new_project("shorts-profile")
    project["settings"].update({"width": 320, "height": 180, "fps": 12})
    project["clips"] = [{"source": {"type": "color", "color": "#102030"}, "duration": 0.5}]
    project["output"] = {"filename": "short.mp4"}
    project_path = tmp_path / "project.json"
    project_path.write_text(json.dumps(project), encoding="utf-8")

    result = render_project(project_path, quality="draft", profile="shorts", timeout=120)

    assert result["verified"] is True
    assert (result["width"], result["height"], result["fps"]) == (1080, 1920, 30.0)
