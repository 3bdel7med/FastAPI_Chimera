from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fast_chimera.analysis.project_intelligence import ProjectIntelligence
from fast_chimera.analysis.scanner import ProjectScanner
from fast_chimera.analysis.symbol_index import format_symbol_index
from fast_chimera.api.jobs import Job, JobReporter
from fast_chimera.cli import dependencies
from fast_chimera.config import get_settings
from fast_chimera.engine.factory import create_build_engine
from fast_chimera.engine.options import options_for_mode
from fast_chimera.planning.blueprint import attach_blueprint_to_state, create_project_blueprint
from fast_chimera.planning.blueprint_repository import JsonBlueprintRepository
from fast_chimera.planning.planner import Planner
from fast_chimera.planning.schemas import FeatureCatalog
from fast_chimera.scaffold.scaffolder import Scaffolder
from fast_chimera.state.factory import create_initial_state
from fast_chimera.state.integrity import reconcile_resume_state
from fast_chimera.state.repository import JsonStateRepository
from fast_chimera.verification.verifier import ProjectVerifier


async def run_build(job: Job, root: Path, prompt: str, *, test: bool = False, force: bool = False, batch_size: int | None = None) -> None:
    reporter = JobReporter(job)
    try:
        settings = get_settings()
        size = batch_size or settings.chimera_batch_size
        job.status = "running"
        await job.emit("job_started", operation="build", project=str(root))
        async with dependencies.create_llm_client(settings) as llm:
            planner = Planner(llm)
            catalog = await planner.discover_features(prompt)
            catalog = catalog.select()
            await job.emit("feature_catalog_ready", project_name=catalog.project_name, features=len(catalog.features))
            roadmap = await planner.create_roadmap(prompt, catalog)
            options = options_for_mode(
                "build", verify=True, run_tests=test, force=force, batch_size=size,
                max_repair_attempts=settings.chimera_repair_attempts,
            )
            blueprint = await create_project_blueprint(
                planner, prompt, catalog, roadmap, mode="build",
                allowed_folders=options.allowed_folders, protected_paths=options.protected_paths,
            )
            await job.emit("blueprint_ready", files=len(blueprint.files), phases=len(blueprint.phases))
            root.mkdir(parents=True, exist_ok=True)
            Scaffolder().create(root, catalog.project_name)
            state = create_initial_state(prompt, catalog, roadmap, "build")
            attach_blueprint_to_state(state, blueprint)
            JsonBlueprintRepository(root).save(blueprint)
            JsonStateRepository(root).save(state)
            await create_build_engine(root, llm, options, reporter).run(state)
        job.result = {"project_path": str(root), "project_name": catalog.project_name, "phases": len(state.phases), "tests_requested": test}
        job.status = "succeeded"
        await job.emit("job_succeeded", **job.result)
    except Exception as exc:
        job.status = "failed"
        job.error = f"{type(exc).__name__}: {exc}"
        await job.emit("job_failed", error=job.error)
    finally:
        reporter.close()
        job.finished_at = datetime.now(timezone.utc).isoformat()


async def run_add(job: Job, root: Path, prompt: str, *, force: bool = False, batch_size: int | None = None) -> None:
    reporter = JobReporter(job)
    try:
        settings = get_settings()
        size = batch_size or settings.chimera_batch_size
        job.status = "running"
        await job.emit("job_started", operation="add", project=str(root))
        catalog = FeatureCatalog.from_request(prompt)
        intelligence = ProjectIntelligence(root)
        stats = intelligence.refresh()
        symbols = intelligence.build_context(prompt)
        symbols = format_symbol_index(ProjectScanner(root).scan()) + "\n\n" + symbols
        async with dependencies.create_llm_client(settings) as llm:
            roadmap = await Planner(llm).create_roadmap(prompt, catalog, mode="add", project_symbols=symbols)
            await job.emit("roadmap_ready", phases=len(roadmap.phases), indexed_files=stats["files"], changed=stats["changed"])
            state = create_initial_state(prompt, catalog, roadmap, "add")
            JsonStateRepository(root).save(state)
            options = options_for_mode(
                "add", verify=True, batch_size=size,
                max_repair_attempts=settings.chimera_repair_attempts, force=force,
            )
            await create_build_engine(root, llm, options, reporter).run(state)
        job.result = {"project_path": str(root), "project_name": catalog.project_name, "phases": len(state.phases), "index": stats}
        job.status = "succeeded"
        await job.emit("job_succeeded", **job.result)
    except Exception as exc:
        job.status = "failed"
        job.error = f"{type(exc).__name__}: {exc}"
        await job.emit("job_failed", error=job.error)
    finally:
        reporter.close()
        job.finished_at = datetime.now(timezone.utc).isoformat()


async def run_resume(job: Job, root: Path, *, test: bool = False, force: bool = False) -> None:
    reporter = JobReporter(job)
    try:
        settings = get_settings()
        job.status = "running"
        await job.emit("job_started", operation="resume", project=str(root))
        repository = JsonStateRepository(root)
        state = repository.load()
        if state.schema_version >= 2:
            blueprint = JsonBlueprintRepository(root).load()
            expected = {
                phase.phase.id: {
                    "outline": phase.phase.model_dump(mode="json"),
                    "files": [spec.model_dump(mode="json") for spec in phase.files],
                    "required_packages": phase.required_packages,
                }
                for phase in blueprint.phases
            }
            actual = {
                phase.outline.id: {
                    "outline": phase.outline.model_dump(mode="json"),
                    "files": [spec.model_dump(mode="json") for spec in phase.files],
                    "required_packages": phase.required_packages,
                }
                for phase in state.phases
            }
            if blueprint.project_name != state.catalog.project_name or blueprint.request != state.prompt or expected != actual:
                raise ValueError("Saved architecture blueprint and execution manifest do not match.")
        invalidated = reconcile_resume_state(root, state, force=force)
        if invalidated:
            repository.save(state)
        options = options_for_mode(
            state.mode, verify=True, run_tests=test, batch_size=settings.chimera_batch_size,
            max_repair_attempts=settings.chimera_repair_attempts, force=force,
        )
        async with dependencies.create_llm_client(settings) as llm:
            await create_build_engine(root, llm, options, reporter).run(state)
        job.result = {"project_path": str(root), "invalidated_files": invalidated, "tests_requested": test}
        job.status = "succeeded"
        await job.emit("job_succeeded", **job.result)
    except Exception as exc:
        job.status = "failed"
        job.error = f"{type(exc).__name__}: {exc}"
        await job.emit("job_failed", error=job.error)
    finally:
        reporter.close()
        job.finished_at = datetime.now(timezone.utc).isoformat()


def run_scan(root: Path) -> dict[str, Any]:
    summary = ProjectScanner(root).scan()
    stats = ProjectIntelligence(root).refresh()
    return {"summary": summary.to_dict(), "index": stats}


def run_tests(root: Path) -> dict[str, Any]:
    result = ProjectVerifier(root).run_pytest()
    return {"ok": result.ok, "return_code": result.return_code, "output": result.output}


async def run_change(job: Job, root: Path, prompt: str, *, operation: str) -> None:
    """Run AI-assisted fix/refactor through the proven add workflow with recovery snapshot."""
    from fast_chimera.maintenance.snapshots import SnapshotService

    service = SnapshotService(root)
    snapshot = await asyncio.to_thread(service.create, f"Before {operation}: {prompt[:100]}", kind="operation")
    await run_add(job, root, prompt)
    if job.status != "succeeded":
        try:
            result = await asyncio.to_thread(service.restore, snapshot["id"])
            await job.emit("recovery_restored", snapshot_id=snapshot["id"], recovery_snapshot=result["recovery_snapshot"])
        except Exception as restore_error:
            job.error = f"{job.error}; automatic recovery failed: {restore_error}"
            await job.emit("recovery_failed", error=str(restore_error))
