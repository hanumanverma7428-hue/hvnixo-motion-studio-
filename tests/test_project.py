from hvnixo.engine.project import new_project,validate_project
def test_new_project_requires_clips():
    assert any("clips" in e for e in validate_project(new_project("test")))
def test_valid_project():
    p=new_project("test"); p["clips"]=[{"source":"media/a.mp4","duration":2}]
    assert validate_project(p)==[]
