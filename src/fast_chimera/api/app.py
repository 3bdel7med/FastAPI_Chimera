from __future__ import annotations

import asyncio
import hmac
import os
import re
import shutil
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from fast_chimera.api.jobs import JobStore
from fast_chimera.api.service import run_add, run_build, run_resume, run_scan, run_tests, run_change


class BuildRequest(BaseModel):
    prompt: str = Field(min_length=5, max_length=20_000)
    project_name: str | None = Field(default=None, max_length=80)
    run_tests: bool = False
    force: bool = False
    batch_size: int | None = Field(default=None, ge=1, le=30)


class AddRequest(BaseModel):
    project_path: str
    prompt: str = Field(min_length=3, max_length=20_000)
    force: bool = False
    batch_size: int | None = Field(default=None, ge=1, le=30)


class ProjectRequest(BaseModel):
    project_path: str


class ResumeRequest(BaseModel):
    project_path: str
    run_tests: bool = False
    force: bool = False


class ChangeRequest(BaseModel):
    project_path: str
    prompt: str = Field(min_length=3, max_length=20_000)


class RefactorRequest(BaseModel):
    project_path: str
    file: str = Field(min_length=1, max_length=500)
    instructions: str = Field(min_length=3, max_length=20_000)
    force: bool = False


class ImpactRequest(BaseModel):
    project_path: str
    file: str = Field(min_length=1, max_length=500)


class ValidateRequest(BaseModel):
    project_path: str
    run_tests: bool = False
    run_ruff: bool = False


class RollbackRequest(BaseModel):
    project_path: str
    snapshot_id: str | None = None


class AIRequest(BaseModel):
    prompt: str = Field(default="Reply with exactly: FastChimera AI is connected.", min_length=3, max_length=2000)


jobs = JobStore()
app = FastAPI(title="FastChimera API", version="0.6.0", description="HTTP interface for the FastChimera project-generation engine.")
_cors_setting = os.getenv(
    "CHIMERA_API_CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000",
)
_cors_origins = [item.strip() for item in _cors_setting.split(",") if item.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


def workspace_root() -> Path:
    root = Path(os.getenv("CHIMERA_API_WORKSPACE", "./chimera-workspace")).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


async def authenticate(authorization: str | None = Header(default=None)) -> None:
    expected = os.getenv("CHIMERA_API_TOKEN")
    if not expected:
        return
    supplied = authorization.removeprefix("Bearer ") if authorization else ""
    if not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Missing or invalid API bearer token.")


def resolve_project_path(raw: str, *, must_exist: bool = True) -> Path:
    base = workspace_root()
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = base / candidate
    resolved = candidate.resolve()
    if resolved != base and base not in resolved.parents:
        raise HTTPException(status_code=403, detail="Project path must be inside CHIMERA_API_WORKSPACE.")
    if must_exist and not resolved.is_dir():
        raise HTTPException(status_code=404, detail="Project directory was not found inside the configured workspace.")
    return resolved


def safe_project_name(value: str | None, prompt: str) -> str:
    raw = value or re.sub(r"[^a-zA-Z0-9_-]+", "-", prompt.lower()).strip("-")[:48] or "chimera-project"
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw).strip(".-_")
    if not clean or clean in {".", ".."}:
        raise HTTPException(status_code=422, detail="Invalid project_name.")
    return clean[:80]


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "fast-chimera-api", "version": "0.6.0"}


@app.post("/v1/build", status_code=202, dependencies=[Depends(authenticate)])
async def build_project(payload: BuildRequest) -> dict[str, Any]:
    name = safe_project_name(payload.project_name, payload.prompt)
    root = resolve_project_path(name, must_exist=False)
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise HTTPException(status_code=409, detail="Target project directory already exists and is not empty.")
    job = jobs.create("build")
    asyncio.create_task(run_build(job, root, payload.prompt, test=payload.run_tests, force=payload.force, batch_size=payload.batch_size))
    return {"job": job.public(), "events_url": f"/v1/jobs/{job.id}/events"}


@app.post("/v1/projects/upload", status_code=201, dependencies=[Depends(authenticate)])
async def upload_project(project_name: str, archive: UploadFile = File(...)) -> dict[str, Any]:
    """Upload a ZIP project from a browser into the configured workspace."""
    name = safe_project_name(project_name, project_name)
    if not archive.filename or not archive.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=415, detail="Upload a .zip archive.")
    base = workspace_root()
    root = resolve_project_path(name, must_exist=False)
    if root.exists():
        raise HTTPException(status_code=409, detail="A project with this name already exists in the workspace.")
    content = await archive.read(50 * 1024 * 1024 + 1)
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="ZIP archive exceeds the 50 MB upload limit.")
    import io

    staging = base / f".upload-{uuid.uuid4().hex}"
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zipped:
            entries = zipped.infolist()
            if len(entries) > 10_000 or sum(item.file_size for item in entries) > 500 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Archive expands beyond the allowed project limits.")
            for item in entries:
                member = PurePosixPath(item.filename)
                mode = item.external_attr >> 16
                if member.is_absolute() or ".." in member.parts or "\\" in item.filename or (mode & 0o170000) == 0o120000:
                    raise HTTPException(status_code=400, detail="Archive contains an unsafe path or symbolic link.")
            staging.mkdir(parents=True, exist_ok=False)
            zipped.extractall(staging)
        children = list(staging.iterdir())
        if len(children) == 1 and children[0].is_dir() and not (staging / "pyproject.toml").exists() and not (staging / "app").exists():
            wrapper = children[0]
            for child in list(wrapper.iterdir()):
                child.rename(staging / child.name)
            wrapper.rmdir()
        staging.rename(root)
    except zipfile.BadZipFile as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise HTTPException(status_code=400, detail="Invalid ZIP archive.") from exc
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return {"project_path": name, "files": sum(1 for path in root.rglob("*") if path.is_file())}


@app.post("/v1/add", status_code=202, dependencies=[Depends(authenticate)])
async def add_feature(payload: AddRequest) -> dict[str, Any]:
    root = resolve_project_path(payload.project_path)
    job = jobs.create("add")
    asyncio.create_task(run_add(job, root, payload.prompt, force=payload.force, batch_size=payload.batch_size))
    return {"job": job.public(), "events_url": f"/v1/jobs/{job.id}/events"}


@app.post("/v1/scan", dependencies=[Depends(authenticate)])
async def scan_project(payload: ProjectRequest) -> dict[str, Any]:
    root = resolve_project_path(payload.project_path)
    try:
        return await asyncio.to_thread(run_scan, root)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Project scan failed: {exc}") from exc


@app.post("/v1/resume", status_code=202, dependencies=[Depends(authenticate)])
async def resume_project(payload: ResumeRequest) -> dict[str, Any]:
    root = resolve_project_path(payload.project_path)
    job = jobs.create("resume")
    asyncio.create_task(run_resume(job, root, test=payload.run_tests, force=payload.force))
    return {"job": job.public(), "events_url": f"/v1/jobs/{job.id}/events"}


@app.post("/v1/status", dependencies=[Depends(authenticate)])
async def project_status(payload: ProjectRequest) -> dict[str, Any]:
    from fast_chimera.state.repository import JsonStateRepository

    root = resolve_project_path(payload.project_path)
    try:
        state = await asyncio.to_thread(JsonStateRepository(root).load)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=f"No readable Chimera state found: {exc}") from exc
    return state.model_dump(mode="json")


@app.post("/v1/test", dependencies=[Depends(authenticate)])
async def test_project(payload: ProjectRequest) -> dict[str, Any]:
    root = resolve_project_path(payload.project_path)
    try:
        return await asyncio.to_thread(run_tests, root)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Project tests failed to start: {exc}") from exc


@app.post("/v1/fix", status_code=202, dependencies=[Depends(authenticate)])
async def fix_project(payload: ChangeRequest) -> dict[str, Any]:
    root = resolve_project_path(payload.project_path)
    job = jobs.create("fix")
    asyncio.create_task(run_change(job, root, f"FIX REQUEST: {payload.prompt}. Preserve existing public behavior and make the smallest safe corrections.", operation="fix"))
    return {"job": job.public(), "events_url": f"/v1/jobs/{job.id}/events"}


@app.post("/v1/refactor", status_code=202, dependencies=[Depends(authenticate)])
async def refactor_project(payload: RefactorRequest) -> dict[str, Any]:
    from fast_chimera.maintenance.analysis import impact_project
    root = resolve_project_path(payload.project_path)
    impact = await asyncio.to_thread(impact_project, root, payload.file)
    if impact["risk"] == "critical" and not payload.force:
        raise HTTPException(status_code=409, detail={"message": "Critical-impact refactor requires force=true after reviewing impact.", "impact": impact})
    prompt = (f"REFACTOR ONLY {payload.file}: {payload.instructions}. Preserve public API, FastAPI route contracts, "
              "Pydantic schemas, dependency injection, and behavior. Avoid unrelated files.")
    job = jobs.create("refactor")
    asyncio.create_task(run_change(job, root, prompt, operation="refactor"))
    return {"job": job.public(), "impact": impact, "events_url": f"/v1/jobs/{job.id}/events"}


@app.post("/v1/analyze", dependencies=[Depends(authenticate)])
async def analyze_project_endpoint(payload: ProjectRequest) -> dict[str, Any]:
    from fast_chimera.maintenance.analysis import analyze_project
    root = resolve_project_path(payload.project_path)
    return await asyncio.to_thread(analyze_project, root)


@app.post("/v1/impact", dependencies=[Depends(authenticate)])
async def impact_project_endpoint(payload: ImpactRequest) -> dict[str, Any]:
    from fast_chimera.maintenance.analysis import impact_project
    root = resolve_project_path(payload.project_path)
    try:
        return await asyncio.to_thread(impact_project, root, payload.file)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/validate", dependencies=[Depends(authenticate)])
async def validate_project_endpoint(payload: ValidateRequest) -> dict[str, Any]:
    from fast_chimera.maintenance.validation import validate_project
    root = resolve_project_path(payload.project_path)
    return await asyncio.to_thread(validate_project, root, run_tests=payload.run_tests, run_ruff=payload.run_ruff)


@app.post("/v1/index", dependencies=[Depends(authenticate)])
async def index_project_endpoint(payload: ProjectRequest) -> dict[str, Any]:
    from fast_chimera.analysis.project_intelligence import ProjectIntelligence
    root = resolve_project_path(payload.project_path)
    return await asyncio.to_thread(ProjectIntelligence(root).refresh)


@app.get("/v1/snapshots", dependencies=[Depends(authenticate)])
async def list_snapshots(project_path: str) -> list[dict[str, Any]]:
    from fast_chimera.maintenance.snapshots import SnapshotService
    root = resolve_project_path(project_path)
    return await asyncio.to_thread(SnapshotService(root).list)


@app.post("/v1/snapshots", dependencies=[Depends(authenticate)])
async def create_snapshot(payload: ProjectRequest) -> dict[str, Any]:
    from fast_chimera.maintenance.snapshots import SnapshotService
    root = resolve_project_path(payload.project_path)
    return await asyncio.to_thread(SnapshotService(root).create, "API snapshot")


@app.get("/v1/snapshots/{snapshot_id}/diff", dependencies=[Depends(authenticate)])
async def diff_snapshot(snapshot_id: str, project_path: str) -> list[dict[str, str]]:
    from fast_chimera.maintenance.snapshots import SnapshotService
    root = resolve_project_path(project_path)
    try:
        return await asyncio.to_thread(SnapshotService(root).diff, snapshot_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/snapshots/{snapshot_id}/restore", dependencies=[Depends(authenticate)])
async def restore_snapshot(snapshot_id: str, payload: ProjectRequest) -> dict[str, Any]:
    from fast_chimera.maintenance.snapshots import SnapshotService
    root = resolve_project_path(payload.project_path)
    try:
        return await asyncio.to_thread(SnapshotService(root).restore, snapshot_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/rollback", dependencies=[Depends(authenticate)])
async def rollback_project(payload: RollbackRequest) -> dict[str, Any]:
    from fast_chimera.maintenance.snapshots import SnapshotService
    root = resolve_project_path(payload.project_path)
    service = SnapshotService(root)
    entries = await asyncio.to_thread(service.list)
    target = next((item for item in entries if item["id"] == payload.snapshot_id), None) if payload.snapshot_id else next((item for item in entries if item.get("kind") == "operation"), None)
    if not target:
        raise HTTPException(status_code=404, detail="No matching operation snapshot is available.")
    try:
        return await asyncio.to_thread(service.restore, target["id"])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/ai/models", dependencies=[Depends(authenticate)])
async def ai_models() -> dict[str, Any]:
    model = os.getenv("CHIMERA_GEMINI_MODEL", "gemini-3.5-flash-lite")
    return {"provider": "gemini", "configured_model": model, "supported_providers": ["gemini"]}


@app.post("/v1/ai/test", dependencies=[Depends(authenticate)])
async def ai_test(payload: AIRequest) -> dict[str, Any]:
    from fast_chimera.cli.dependencies import create_llm_client
    from fast_chimera.config import get_settings
    try:
        settings = get_settings()
        async with create_llm_client(settings) as llm:
            response = await llm.generate_text(payload.prompt, temperature=0.0)
        return {"ok": True, "provider": "gemini", "model": settings.chimera_gemini_model, "response": response}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI provider test failed: {exc}") from exc


@app.get("/v1/jobs/{job_id}", dependencies=[Depends(authenticate)])
async def get_job(job_id: str) -> dict[str, Any]:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job.public()


@app.get("/v1/jobs/{job_id}/events", dependencies=[Depends(authenticate)])
async def get_events(job_id: str, after: int = 0, wait: float = 0) -> dict[str, Any]:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    if wait > 0 and len(job.events) <= after and job.status in {"queued", "running"}:
        try:
            async with job.condition:
                await asyncio.wait_for(
                    job.condition.wait_for(
                        lambda: len(job.events) > after or job.status not in {"queued", "running"}
                    ),
                    timeout=min(wait, 25),
                )
        except TimeoutError:
            pass
    return {"events": job.events[after:], "next": len(job.events), "status": job.status}


@app.websocket("/v1/ws/jobs/{job_id}")
async def job_events(websocket: WebSocket, job_id: str) -> None:
    expected = os.getenv("CHIMERA_API_TOKEN")
    if expected and not hmac.compare_digest(websocket.query_params.get("token", ""), expected):
        await websocket.close(code=4401)
        return
    job = jobs.get(job_id)
    if job is None:
        await websocket.close(code=4404)
        return
    await websocket.accept()
    cursor = 0
    try:
        while True:
            if cursor < len(job.events):
                for event in job.events[cursor:]:
                    await websocket.send_json(event)
                cursor = len(job.events)
            elif job.status not in {"queued", "running"}:
                await websocket.send_json({"event": "stream_finished", "status": job.status})
                break
            else:
                async with job.condition:
                    await job.condition.wait_for(lambda: len(job.events) > cursor or job.status not in {"queued", "running"})
    except WebSocketDisconnect:
        return
