from hvnixo.engine.project import apply_preset, new_project, validate_project


def _valid_project():
    project = new_project("test")
    project["clips"] = [{"source": {"type": "color", "color": "#102030"}, "duration": 2}]
    return project


def test_new_project_requires_clips():
    assert any("clips" in error for error in validate_project(new_project("test")))


def test_valid_project_with_generated_color_clip():
    assert validate_project(_valid_project()) == []


def test_validator_collects_invalid_settings_layers_and_effects():
    project = _valid_project()
    project["settings"]["width"] = 321
    project["clips"][0]["effects"] = ["invented"]
    project["titles"] = [{"text": "Title", "start": -1, "duration": 1}]
    errors = validate_project(project)
    assert any("even" in error for error in errors)
    assert any("unsupported effect" in error for error in errors)
    assert any("start" in error for error in errors)


def test_keyframe_animation_is_validated():
    project = _valid_project()
    project["clips"][0]["animation"] = {
        "type": "keyframes",
        "keyframes": [
            {"t": 0, "zoom": 1, "x": 0.5, "y": 0.5},
            {"t": 1, "zoom": 1.2, "x": 0.8, "y": 0.3},
        ],
    }
    assert validate_project(project) == []
    project["clips"][0]["animation"]["keyframes"][1]["t"] = 3
    assert any("within clip duration" in error for error in validate_project(project))


def test_apply_preset_deep_copies_project():
    project = _valid_project()
    updated = apply_preset(project, {"id": "test", "effects": ["vintage"], "style": {"tone": "warm"}})
    assert updated["clips"][0]["effects"] == ["vintage"]
    assert project["clips"][0].get("effects") is None
    assert updated["metadata"]["preset"] == "test"
