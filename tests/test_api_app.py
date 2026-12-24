from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient

from fast_chimera.api.app import app


def test_health_endpoint() -> None:
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json()["service"] == "fast-chimera-api"


def test_upload_project_zip_and_reject_path_escape(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CHIMERA_API_WORKSPACE", str(tmp_path / "workspace"))
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("sample-api/app/main.py", "app = None\n")
    archive.seek(0)

    client = TestClient(app)
    response = client.post(
        "/v1/projects/upload?project_name=sample-api",
        files={"archive": ("sample-api.zip", archive.getvalue(), "application/zip")},
    )
    assert response.status_code == 201
    assert response.json()["files"] == 1

    escaped = client.post("/v1/scan", json={"project_path": "../../outside"})
    assert escaped.status_code == 403


def test_maintenance_read_only_endpoints(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CHIMERA_API_WORKSPACE", str(tmp_path / "workspace"))
    project = tmp_path / "workspace" / "sample"
    project.mkdir(parents=True)
    (project / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (project / "main.py").write_text("from service import run\n", encoding="utf-8")
    client = TestClient(app)

    analyzed = client.post("/v1/analyze", json={"project_path": "sample"})
    assert analyzed.status_code == 200
    assert analyzed.json()["files_analyzed"] == 2

    impact = client.post("/v1/impact", json={"project_path": "sample", "file": "service.py"})
    assert impact.status_code == 200
    assert "main.py" in impact.json()["direct_dependents"]

    validated = client.post("/v1/validate", json={"project_path": "sample"})
    assert validated.status_code == 200 and validated.json()["ok"] is True

    created = client.post("/v1/snapshots", json={"project_path": "sample"})
    assert created.status_code == 200
    assert created.json()["id"]
