"""Atomic persistence for the approved project architecture."""
from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from fast_chimera.core.exceptions import StateError
from fast_chimera.planning.schemas import ProjectBlueprint


class JsonBlueprintRepository:
    def __init__(self, project_root: Path) -> None:
        self.path = Path(project_root) / ".fast-chimera" / "project_blueprint.json"

    def save(self, blueprint: ProjectBlueprint) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(blueprint.model_dump_json(indent=2), encoding="utf-8")
        os.replace(temporary, self.path)

    def load(self) -> ProjectBlueprint:
        if not self.path.exists():
            raise StateError(f"Missing project architecture blueprint: {self.path}")
        try:
            return ProjectBlueprint.model_validate_json(self.path.read_text(encoding="utf-8"))
        except (ValidationError, ValueError) as error:
            raise StateError(f"Project architecture blueprint is corrupt: {error}") from error
