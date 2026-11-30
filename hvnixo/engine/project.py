from copy import deepcopy

def new_project(name):
    return {"schema_version": 1, "name": name,
            "settings": {"width": 1920, "height": 1080, "fps": 30, "background": "black"},
            "clips": [], "audio": [], "captions": None, "output": {"filename": "final.mp4"}}

def validate_project(project):
    errors = []
    if not isinstance(project, dict): return ["Project root must be a JSON object."]
    if project.get("schema_version") != 1: errors.append("schema_version must be 1.")
    settings = project.get("settings", {})
    for key in ("width", "height", "fps"):
        if not isinstance(settings.get(key), (int, float)) or settings[key] <= 0:
            errors.append(f"settings.{key} must be a positive number.")
    clips = project.get("clips")
    if not isinstance(clips, list) or not clips:
        errors.append("clips must be a non-empty array.")
        return errors
    for i, clip in enumerate(clips):
        if not isinstance(clip, dict): errors.append(f"clips[{i}] must be an object."); continue
        if not clip.get("source"): errors.append(f"clips[{i}].source is required.")
        if not isinstance(clip.get("duration"), (int, float)) or clip["duration"] <= 0:
            errors.append(f"clips[{i}].duration must be > 0.")
        t = clip.get("transition", {}).get("type")
        if t and t not in ("fade","wipeleft","wiperight","slideleft","slideright","circleopen","dissolve"):
            errors.append(f"clips[{i}] has unsupported transition {t}.")
    for i, a in enumerate(project.get("audio", [])):
        if not a.get("source"): errors.append(f"audio[{i}].source is required.")
    return errors

def apply_preset(project, preset):
    result = deepcopy(project)
    result.setdefault("style", {}).update(preset.get("style", {}))
    for clip in result.get("clips", []):
        clip.setdefault("effects", [])
        for effect in preset.get("effects", []):
            if effect not in clip["effects"]: clip["effects"].append(effect)
    result.setdefault("metadata", {})["preset"] = preset.get("id")
    return result
