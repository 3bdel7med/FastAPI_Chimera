"""Project-wide architecture blueprint approved before code generation."""
from __future__ import annotations

from collections import defaultdict

from pydantic import BaseModel, Field, field_validator, model_validator

from fast_chimera.planning.schemas.files import FileSpec
from fast_chimera.planning.schemas.roadmap import PhaseOutline
from fast_chimera.core.paths import normalize_relative_path


class ArchitecturePhase(BaseModel):
    phase: PhaseOutline
    files: list[FileSpec] = Field(min_length=1)
    required_packages: list[str] = Field(default_factory=list)


class ProjectBlueprint(BaseModel):
    schema_version: int = 1
    project_name: str
    request: str
    architecture_version: int = 1
    external_files: list[str] = Field(default_factory=list, description="Known scaffold or pre-existing project files outside this generated blueprint")
    phases: list[ArchitecturePhase]

    @field_validator("external_files")
    @classmethod
    def validate_external_paths(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(normalize_relative_path(path) for path in value))

    @property
    def files(self) -> list[FileSpec]:
        return [item for phase in self.phases for item in phase.files]

    @model_validator(mode="after")
    def validate_file_graph(self) -> "ProjectBlueprint":
        owners: dict[str, int] = {}
        for phase_index, phase in enumerate(self.phases):
            for spec in phase.files:
                if spec.path in owners:
                    raise ValueError(f"Duplicate planned file path: {spec.path}")
                owners[spec.path] = phase_index

        graph: dict[str, list[str]] = defaultdict(list)
        for phase_index, phase in enumerate(self.phases):
            for spec in phase.files:
                for dependency in spec.depends_on:
                    if dependency not in owners:
                        if dependency not in self.external_files:
                            raise ValueError(f"{spec.path} depends on an unplanned and unknown file: {dependency}")
                        continue
                    if owners[dependency] > phase_index:
                        raise ValueError(f"{spec.path} depends on a file in a later phase: {dependency}")
                    graph[spec.path].append(dependency)

        # If an import points to another planned module, its requested symbols must be exported there.
        specs_by_path = {spec.path: spec for phase in self.phases for spec in phase.files}
        for phase in self.phases:
            for spec in phase.files:
                for imported in spec.imports:
                    module_path = imported.module.replace(".", "/") + ".py"
                    provider = specs_by_path.get(module_path)
                    if provider is None:
                        continue  # external package or scaffold module
                    exported_names = {item.name for item in provider.exports}
                    missing = set(imported.symbols) - exported_names
                    if missing:
                        raise ValueError(
                            f"{spec.path} imports {sorted(missing)} from {imported.module}, "
                            f"but {module_path} does not export them"
                        )

        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(path: str) -> None:
            if path in visiting:
                raise ValueError(f"Circular file dependency detected at {path}")
            if path in visited:
                return
            visiting.add(path)
            for dependency in graph[path]:
                visit(dependency)
            visiting.remove(path)
            visited.add(path)

        for path in owners:
            visit(path)
        return self
