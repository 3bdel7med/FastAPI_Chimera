from __future__ import annotations

from dataclasses import dataclass

from fast_chimera.scaffold.constants import PROTECTED_PATHS


@dataclass(frozen=True)
class EngineOptions:
    verify: bool = True
    run_tests: bool = False
    force: bool = False
    batch_size: int = 4
    max_repair_attempts: int = 2
    protected_paths: frozenset[str] = PROTECTED_PATHS
    allowed_folders: tuple[str, ...] | None = ("app", "tests")
    main_file: str | None = "app/main.py"

    @classmethod
    def for_new_project(cls, *, verify: bool, run_tests: bool = False, force: bool, batch_size: int, max_repair_attempts: int) -> EngineOptions:
        """A freshly scaffolded project: the scaffold is protected, generation stays in app/ and tests/."""
        return cls(verify=verify, run_tests=run_tests, force=force, batch_size=batch_size, max_repair_attempts=max_repair_attempts)

    @classmethod
    def for_existing_project(cls, *, verify: bool, run_tests: bool = False, batch_size: int, max_repair_attempts: int, force: bool = False) -> EngineOptions:
        """Someone else's layout: nothing is protected by name and any folder is allowed."""
        return cls(
            verify=verify,
            run_tests=run_tests,
            force=force,
            batch_size=batch_size,
            max_repair_attempts=max_repair_attempts,
            protected_paths=frozenset(),
            allowed_folders=None,
        )


def options_for_mode(mode: str, *, verify: bool, run_tests: bool = False, batch_size: int, max_repair_attempts: int, force: bool = False) -> EngineOptions:
    """`build` and `add` follow different safety rules; the saved state remembers which one is in use."""
    if mode == "add":
        return EngineOptions.for_existing_project(verify=verify, run_tests=run_tests, batch_size=batch_size, max_repair_attempts=max_repair_attempts, force=force)
    return EngineOptions.for_new_project(verify=verify, run_tests=run_tests, force=force, batch_size=batch_size, max_repair_attempts=max_repair_attempts)
