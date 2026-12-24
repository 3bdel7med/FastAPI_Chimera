"""Create and validate the complete file-level architecture before generation."""
from __future__ import annotations

from pydantic import ValidationError

from fast_chimera.core.exceptions import PlanningError
from fast_chimera.core.paths import normalize_relative_path
from fast_chimera.planning.file_plan import order_by_dependencies
from fast_chimera.planning.planner import Planner
from fast_chimera.planning.prompts.phase import PhasePromptInput
from fast_chimera.planning.schemas import ArchitecturePhase, FeatureCatalog, FileSpec, ProjectBlueprint, Roadmap
from fast_chimera.state.models import BuildState


def _allowed(path: str, folders: tuple[str, ...] | None, protected: frozenset[str]) -> bool:
    try:
        normalized = normalize_relative_path(path)
    except Exception:
        return False
    if normalized in protected:
        return False
    return folders is None or any(normalized == folder or normalized.startswith(folder.rstrip("/") + "/") for folder in folders)


def _project_file_dependencies(spec: FileSpec, project_roots: set[str]) -> list[str]:
    """Return only dependencies that belong to this project's file tree.

    Import contracts also describe third-party and standard-library modules. Those
    modules must never be converted into generated ``.py`` paths.
    """
    explicit = [
        dependency for dependency in spec.depends_on
        if dependency.split("/", 1)[0] in project_roots
    ]
    inferred = [
        imported.module.replace(".", "/") + ".py"
        for imported in spec.imports
        if imported.module.split(".", 1)[0] in project_roots
    ]
    return list(dict.fromkeys(
        dependency for dependency in [*explicit, *inferred]
        if dependency != spec.path
    ))


async def create_project_blueprint(
    planner: Planner,
    request: str,
    catalog: FeatureCatalog,
    roadmap: Roadmap,
    *,
    mode: str,
    allowed_folders: tuple[str, ...] | None,
    protected_paths: frozenset[str],
) -> ProjectBlueprint:
    validation_feedback = ""
    for attempt in range(2):
        phases: list[ArchitecturePhase] = []
        roadmap_summary = "\n".join(f"{p.id}. {p.name} - {p.goal}" for p in roadmap.phases)
        for phase in roadmap.phases:
            planned_context = _planned_architecture_context(phases)
            if validation_feedback:
                planned_context += "\n\nPREVIOUS BLUEPRINT VALIDATION ERRORS TO FIX: " + validation_feedback
            prompt_input = PhasePromptInput(
                request=request,
                catalog=catalog,
                roadmap_summary=roadmap_summary,
                phase=phase,
                project_symbols=planned_context or "(new project; no earlier phase files planned yet)",
                mode=mode,
                allowed_folders=", ".join(f"{x}/" for x in allowed_folders) if allowed_folders else "the project root",
                protected_files=", ".join(sorted(protected_paths)) or "none",
            )
            plan = await planner.plan_phase(prompt_input)
            kept = [spec for spec in plan.files if _allowed(spec.path, allowed_folders, protected_paths)]
            phases.append(ArchitecturePhase(phase=phase, files=kept, required_packages=plan.required_packages))

        # Derive file dependencies from explicit imports as well as the LLM's dependency list.
        for phase in phases:
            for spec in phase.files:
                inferred = [item.module.replace(".", "/") + ".py" for item in spec.imports]
                spec.depends_on = list(dict.fromkeys(
                    dep for dep in [*spec.depends_on, *inferred] if dep != spec.path
                ))
            phase.files = order_by_dependencies(phase.files)

        try:
            return ProjectBlueprint(
                project_name=catalog.project_name,
                request=request,
                external_files=sorted(protected_paths),
                phases=phases,
            )
        except ValidationError as error:
            validation_feedback = str(error)[:5000]
            if attempt == 1:
                raise PlanningError(
                    "The complete file architecture could not pass consistency validation after two planning attempts: "
                    + validation_feedback
                ) from error

    raise PlanningError("Unable to create a valid project architecture blueprint.")


def _planned_architecture_context(phases: list[ArchitecturePhase]) -> str:
    """Expose earlier phases' agreed interfaces to later phase planners."""
    lines: list[str] = []
    for phase in phases:
        lines.append(f"PHASE {phase.phase.id}: {phase.phase.name}")
        for spec in phase.files:
            exports = ", ".join(
                f"{item.name} ({item.signature})" if item.signature else item.name
                for item in spec.exports
            ) or "no declared public exports"
            lines.append(f"- {spec.path}: {spec.purpose}; exports: {exports}")
    return "\n".join(lines)

def attach_blueprint_to_state(state: BuildState, blueprint: ProjectBlueprint) -> None:
    """Freeze each phase's file plan into resumable state before the first file is written."""
    by_phase = {item.phase.id: item for item in blueprint.phases}
    for phase_state in state.phases:
        planned = by_phase[phase_state.outline.id]
        phase_state.files = planned.files
        phase_state.status = "planned"
        for spec in planned.files:
            state.file_statuses.setdefault(spec.path, "pending")
        phase_state.required_packages = planned.required_packages
