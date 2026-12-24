from __future__ import annotations

from pathlib import Path

from fast_chimera.analysis.project_intelligence import ProjectIntelligence
from fast_chimera.analysis.scanner import ProjectScanner
from fast_chimera.analysis.symbol_index import format_symbol_index
from fast_chimera.generation.context import GenerationContext
from fast_chimera.state.models import BuildState, PhaseState


class ContextFactory:
    """Builds the context for one file: the request, the phase, and what the project contains right now."""

    def __init__(self, scanner: ProjectScanner, project_root: str | Path | None = None) -> None:
        self._scanner = scanner
        self._intelligence = ProjectIntelligence(project_root or scanner.project_root)

    def project_symbols(self) -> str:
        return format_symbol_index(self._scanner.scan())

    def create(self, state: BuildState, phase: PhaseState) -> GenerationContext:
        symbols = self.project_symbols()
        if state.mode == "add":
            symbols += "\n\n" + self._intelligence.build_context(state.prompt)
        return GenerationContext(
            product_request=state.prompt,
            catalog=state.catalog,
            phase=phase.outline,
            project_symbols=symbols,
            mode=state.mode,
        )
