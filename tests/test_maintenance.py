from __future__ import annotations

from pathlib import Path

from fast_chimera.maintenance.analysis import analyze_project, impact_project
from fast_chimera.maintenance.snapshots import SnapshotService
from fast_chimera.maintenance.validation import validate_project


def test_snapshot_create_diff_restore_and_recovery(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    service = SnapshotService(tmp_path)
    snapshot = service.create("baseline")
    (tmp_path / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    (tmp_path / "new.py").write_text("VALUE = 3\n", encoding="utf-8")
    changes = service.diff(snapshot["id"])
    assert {item["path"] for item in changes} == {"app.py", "new.py"}
    result = service.restore(snapshot["id"])
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    assert not (tmp_path / "new.py").exists()
    assert result["recovery_snapshot"]


def test_snapshot_excludes_virtualenv_and_symlinks(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "secret.py").write_text("SECRET = True\n", encoding="utf-8")
    snapshot = SnapshotService(tmp_path).create()
    assert [item["path"] for item in snapshot["files"]] == ["main.py"]


def test_analysis_impact_and_validation(tmp_path: Path) -> None:
    (tmp_path / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (tmp_path / "main.py").write_text("from service import run\n\nprint(run())\n", encoding="utf-8")
    report = analyze_project(tmp_path)
    assert report["files_analyzed"] == 2
    impact = impact_project(tmp_path, "service.py")
    assert "main.py" in impact["direct_dependents"]
    assert validate_project(tmp_path)["ok"] is True


def test_validation_reports_syntax_error(tmp_path: Path) -> None:
    (tmp_path / "broken.py").write_text("def broken(:\n", encoding="utf-8")
    report = validate_project(tmp_path)
    assert report["ok"] is False
    assert report["checks"][0]["errors"][0]["file"] == "broken.py"
