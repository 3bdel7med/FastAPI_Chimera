"""Responsibility: lightweight import verification after a generated batch."""

from __future__ import annotations

from pathlib import Path

from fast_chimera.core.paths import path_to_module
from fast_chimera.engine.verification_loop import VerificationLoop
from fast_chimera.planning.schemas import FileSpec
from fast_chimera.state.models import BuildState
from fast_chimera.verification.verifier import Verifier


class BatchVerification:
    def __init__(self, verifier: Verifier, loop: VerificationLoop, project_root: Path, main_file: str | None) -> None:
        self._verifier = verifier
        self._loop = loop
        self._root = Path(project_root)
        self._main_file = main_file

    async def check_imports(self, state: BuildState, written_specs: list[FileSpec]) -> bool:
        modules = [path_to_module(spec.path) for spec in written_specs if spec.kind != "test"]
        if not modules:
            return True
        if self._main_file and (self._root / self._main_file).exists():
            modules.append(path_to_module(self._main_file))
        return await self._loop.run(state, "import check", lambda: self._verifier.check_imports(modules))

