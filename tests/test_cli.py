import json

from hvnixo.cli import main


def test_init_emits_machine_readable_result_and_never_overwrites(tmp_path, capsys):
    assert main(["init", "history", "--output", str(tmp_path), "--json"]) == 0
    created = json.loads(capsys.readouterr().out)
    project_file = tmp_path / "history" / "project.json"
    assert created["ok"] is True
    assert project_file.is_file()

    project_file.write_text('{"preserve": true}', encoding="utf-8")
    assert main(["init", "history", "--output", str(tmp_path), "--json"]) == 1
    failure = json.loads(capsys.readouterr().out)
    assert failure["status"] == "failed"
    assert json.loads(project_file.read_text(encoding="utf-8")) == {"preserve": True}


def test_validate_json_returns_errors_and_nonzero_exit(tmp_path, capsys):
    project = tmp_path / "bad.json"
    project.write_text('{"schema_version":1,"settings":{},"clips":[]}', encoding="utf-8")
    assert main(["validate", str(project), "--json"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is False
    assert result["errors"]
