from __future__ import annotations

import asyncio
import json
from pathlib import Path

import typer

from fast_chimera.analysis.project_intelligence import ProjectIntelligence
from fast_chimera.cli.ui.console import console
from fast_chimera.maintenance.analysis import analyze_project, impact_project
from fast_chimera.maintenance.snapshots import SnapshotService
from fast_chimera.maintenance.validation import validate_project

maintenance_app = typer.Typer(help="Analyze, validate, and safely maintain a FastAPI project.", no_args_is_help=True)
snapshot_app = typer.Typer(help="Create and manage local project snapshots.", no_args_is_help=True)
ai_app = typer.Typer(help="AI provider diagnostics and model information.", no_args_is_help=True)


@maintenance_app.command("analyze")
def analyze(path: Path = typer.Argument(Path(".")), as_json: bool = typer.Option(False, "--json")) -> None:
    """Analyze Python architecture and dependency relationships locally."""
    report = analyze_project(path)
    if as_json:
        console.print_json(json.dumps(report))
        return
    console.print(f"[bold]FastChimera Architecture Report[/bold]\nFiles: {report['files_analyzed']} | Score: {report['score']}/100 | Edges: {len(report['edges'])} | Cycles: {len(report['cycles'])}")
    for finding in report["findings"]:
        console.print(f"[{finding['severity']}] {finding['code']} {finding.get('file', '')}: {finding['message']}")
    if not report["findings"]:
        console.print("No deterministic architecture findings detected.")


@maintenance_app.command("impact")
def impact(file: str = typer.Argument(...), path: Path = typer.Option(Path("."), "--project"), as_json: bool = typer.Option(False, "--json")) -> None:
    """Estimate direct/transitive impact of changing a Python module."""
    report = impact_project(path, file)
    if as_json:
        console.print_json(json.dumps(report))
        return
    console.print(f"[bold]Impact: {report['target']}[/bold] Risk: {report['risk']} ({report['risk_score']}/100)")
    console.print(f"Direct dependents: {len(report['direct_dependents'])}; transitive: {len(report['transitive_dependents'])}")
    for item in report["direct_dependents"]:
        console.print(f"  - {item}")


@maintenance_app.command("validate")
def validate(path: Path = typer.Argument(Path(".")), run_tests: bool = typer.Option(False, "--tests"), ruff: bool = typer.Option(False, "--ruff"), as_json: bool = typer.Option(False, "--json")) -> None:
    """Validate Python syntax; optionally run pytest and Ruff."""
    report = validate_project(path, run_tests=run_tests, run_ruff=ruff)
    if as_json:
        console.print_json(json.dumps(report))
    else:
        for check in report["checks"]:
            console.print(f"[{'green' if check['ok'] else 'red'}]{check['name']}: {'PASS' if check['ok'] else 'FAIL'}[/]")
            if check.get("errors"):
                for error in check["errors"]:
                    console.print(f"  {error['file']}: {error['error']}")
            if check.get("output"):
                console.print(check["output"])
    if not report["ok"]:
        raise typer.Exit(code=1)


@maintenance_app.command("index")
def index(path: Path = typer.Argument(Path(".")), top_k: int = typer.Option(8, "--top-k", min=1, max=50)) -> None:
    """Refresh the local Python project intelligence index."""
    result = ProjectIntelligence(path, max_files=top_k).refresh()
    console.print(f"Index updated: {result['files']} files; {result['changed']} changed; {result['unchanged']} unchanged; {result['skipped']} skipped.")


@snapshot_app.command("create")
def snapshot_create(path: Path = typer.Argument(Path(".")), label: str = typer.Option("Manual project snapshot", "--label")) -> None:
    """Capture a safe local snapshot of the project source files."""
    result = SnapshotService(path).create(label)
    console.print(f"Snapshot created: {result['id']} ({len(result['files'])} files)")


@snapshot_app.command("list")
def snapshot_list(path: Path = typer.Argument(Path("."))) -> None:
    """List available snapshots."""
    items = SnapshotService(path).list()
    if not items:
        console.print("No snapshots found.")
        return
    for item in items:
        console.print(f"{item['id']}\t{item['kind']}\t{item['created_at']}\t{len(item['files'])} files\t{item['label']}")


@snapshot_app.command("diff")
def snapshot_diff(snapshot_id: str, path: Path = typer.Argument(Path("."))) -> None:
    """Show changes since a snapshot."""
    changes = SnapshotService(path).diff(snapshot_id)
    for item in changes:
        console.print(f"\n[{item['status'].upper()}] {item['path']}\n{item['diff']}")
    console.print(f"{len(changes)} changed file(s).")


@snapshot_app.command("restore")
def snapshot_restore(snapshot_id: str, path: Path = typer.Argument(Path(".")), yes: bool = typer.Option(False, "--yes", "-y")) -> None:
    """Restore a snapshot after creating a recovery snapshot."""
    if not yes and not typer.confirm(f"Restore snapshot {snapshot_id}? A recovery snapshot will be created first."):
        raise typer.Abort()
    result = SnapshotService(path).restore(snapshot_id)
    console.print(f"Restored {result['restored']} files. Recovery snapshot: {result['recovery_snapshot']}")


@maintenance_app.command("rollback")
def rollback(snapshot_id: str | None = typer.Argument(None), path: Path = typer.Argument(Path(".")), yes: bool = typer.Option(False, "--yes", "-y")) -> None:
    """Restore a selected or latest snapshot (creates a recovery snapshot first)."""
    service = SnapshotService(path)
    entries = service.list()
    target = next((item for item in entries if item["id"] == snapshot_id), None) if snapshot_id else next((item for item in entries if item.get("kind") == "operation"), None)
    if not target:
        raise typer.BadParameter("No matching operation snapshot is available.")
    if not yes and not typer.confirm(f"Roll back to {target['id']}? A recovery snapshot will be created first."):
        raise typer.Abort()
    result = service.restore(target["id"])
    console.print(f"Rollback complete. Recovery snapshot: {result['recovery_snapshot']}")


@ai_app.command("models")
def ai_models() -> None:
    """Show the configured AI provider/model supported by this distribution."""
    import os
    model = os.getenv("CHIMERA_GEMINI_MODEL", "gemini-3.5-flash-lite")
    console.print(f"Provider: Google Gemini\nConfigured model: {model}")
    console.print("This build currently ships with the Gemini provider adapter.")


@ai_app.command("test")
def ai_test(prompt: str = typer.Option("Reply with exactly: FastChimera AI is connected.", "--prompt")) -> None:
    """Send a small request to the configured AI provider."""
    from fast_chimera.cli.dependencies import create_llm_client
    from fast_chimera.config import get_settings
    async def _run() -> str:
        settings = get_settings()
        async with create_llm_client(settings) as client:
            response = await client.generate_text(prompt)
            return str(response)
    try:
        console.print(asyncio.run(_run()))
    except Exception as exc:
        console.print(f"[red]AI connection failed: {exc}[/red]")
        raise typer.Exit(code=1) from exc


@maintenance_app.command("fix")
def fix(prompt: str = typer.Argument("Resolve detected FastAPI/Python project issues", help="Describe the failure or desired correction."), path: Path = typer.Option(Path("."), "--project")) -> None:
    """Ask the AI engine to fix a Python project; restore the pre-change snapshot on failure."""
    from fast_chimera.api.jobs import Job
    from fast_chimera.api.service import run_change
    import uuid
    job = Job(id=uuid.uuid4().hex, kind="fix")
    asyncio.run(run_change(job, path.resolve(), f"FIX REQUEST: {prompt}. Inspect the existing FastAPI project, preserve public behavior and make the smallest safe corrections.", operation="fix"))
    if job.status != "succeeded":
        console.print(f"[red]Fix failed: {job.error or 'unknown error'}[/red]")
        raise typer.Exit(code=1)
    console.print_json(json.dumps(job.result or {"status": job.status}))


@maintenance_app.command("refactor")
def refactor(file: str = typer.Argument(...), instructions: str = typer.Argument(...), path: Path = typer.Option(Path("."), "--project"), yes: bool = typer.Option(False, "--yes", "-y")) -> None:
    """Refactor a Python module with impact analysis and automatic recovery on failure."""
    report = impact_project(path, file)
    console.print(f"Impact risk: {report['risk']} ({report['risk_score']}/100); dependents: {len(report['direct_dependents'])}")
    if report["risk"] == "critical" and not yes and not typer.confirm("Critical-impact refactor. Continue?"):
        raise typer.Abort()
    from fast_chimera.api.jobs import Job
    from fast_chimera.api.service import run_change
    import uuid
    job = Job(id=uuid.uuid4().hex, kind="refactor")
    prompt = (f"REFACTOR ONLY {file}: {instructions}. Preserve the module's public API, FastAPI route contracts, "
              "Pydantic schemas, dependency injection, and existing behavior. Avoid unrelated files.")
    asyncio.run(run_change(job, path.resolve(), prompt, operation="refactor"))
    if job.status != "succeeded":
        console.print(f"[red]Refactor failed: {job.error or 'unknown error'}[/red]")
        raise typer.Exit(code=1)
    console.print_json(json.dumps(job.result or {"status": job.status}))
