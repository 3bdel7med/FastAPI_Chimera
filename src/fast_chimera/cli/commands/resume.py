"""`fast-chimera resume`: continue an interrupted or failed build from its last checkpoint."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.markup import escape

from fast_chimera.cli import dependencies
from fast_chimera.cli.ui.console import console
from fast_chimera.cli.ui.renderers import render_build_summary
from fast_chimera.cli.ui.reporter import ConsoleReporter
from fast_chimera.cli.ui.runner import run_async_command
from fast_chimera.config import get_settings
from fast_chimera.engine.factory import create_build_engine
from fast_chimera.engine.options import options_for_mode
from fast_chimera.state.repository import JsonStateRepository
from fast_chimera.state.integrity import reconcile_resume_state
from fast_chimera.planning.blueprint_repository import JsonBlueprintRepository
from fast_chimera.core.exceptions import StateError


def resume(
    path: Path = typer.Argument(Path("."), help="Project directory created by `build` or `add`."),
    no_verify: bool = typer.Option(False, "--no-verify", help="Skip lightweight import checks during generation."),
    test: bool = typer.Option(False, "--test", help="Run the full project pytest suite after resuming completes."),
    force: bool = typer.Option(False, "--force", help="Regenerate externally modified generated files and their dependents."),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    """Continue an interrupted or failed build."""

    async def operation(reporter: ConsoleReporter) -> None:
        root = path.resolve()
        repository = JsonStateRepository(root)
        state = repository.load()
        if state.schema_version >= 2:
            blueprint = JsonBlueprintRepository(root).load()
            blueprint_phases = {
                phase.phase.id: {
                    "outline": phase.phase.model_dump(mode="json"),
                    "files": [spec.model_dump(mode="json") for spec in phase.files],
                    "required_packages": phase.required_packages,
                }
                for phase in blueprint.phases
            }
            manifest_phases = {
                phase.outline.id: {
                    "outline": phase.outline.model_dump(mode="json"),
                    "files": [spec.model_dump(mode="json") for spec in phase.files],
                    "required_packages": phase.required_packages,
                }
                for phase in state.phases
            }
            if blueprint.project_name != state.catalog.project_name or blueprint.request != state.prompt or blueprint_phases != manifest_phases:
                raise StateError("The saved architecture blueprint and execution manifest do not match. Refusing an unsafe resume.")
        invalidated = reconcile_resume_state(root, state, force=force)
        if invalidated:
            console.print(f"[yellow]Replanning {len(invalidated)} changed or missing files and their dependents.[/yellow]")
            repository.save(state)
        settings = get_settings()

        finished = sum(1 for phase in state.phases if phase.status == "done")
        console.print(f"Resuming {escape(state.catalog.project_name)}: {finished}/{len(state.phases)} phases already done.")

        options = options_for_mode(
            state.mode, verify=not no_verify, run_tests=test, batch_size=settings.chimera_batch_size,
            max_repair_attempts=settings.chimera_repair_attempts, force=force,
        )
        async with dependencies.create_llm_client(settings) as llm:
            await create_build_engine(root, llm, options, reporter).run(state)
        render_build_summary(state)

    run_async_command(operation, verbose)
