"""Reconcile persisted build progress with files currently present on disk."""
from __future__ import annotations

import hashlib
from pathlib import Path

from fast_chimera.core.exceptions import StateError, UnsafePathError
from fast_chimera.core.paths import normalize_relative_path
from fast_chimera.state.models import BuildState


def reconcile_resume_state(project_root: Path, state: BuildState, *, force: bool = False) -> list[str]:
    """Invalidate missing/changed outputs and their transitive consumers before resuming.

    Changed files are never overwritten silently: the caller must explicitly pass force=True.
    Missing files can be safely regenerated without force.
    """
    root = Path(project_root).resolve()
    changed: list[str] = []
    missing: list[str] = []
    for raw_path, expected_hash in state.file_hashes.items():
        try:
            relative_path = normalize_relative_path(raw_path)
        except UnsafePathError as error:
            raise StateError(f"Unsafe path in saved build manifest: {raw_path}") from error
        path = root / relative_path
        if not path.resolve().is_relative_to(root):
            raise StateError(f"Saved build path resolves outside the project directory: {relative_path}")
        if not path.is_file():
            missing.append(relative_path)
            continue
        actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual_hash != expected_hash:
            changed.append(relative_path)

    # A process may have crashed after writing bytes but before the next manifest checkpoint.
    # A file left in `generating` state is ambiguous, so require explicit force if it exists.
    for phase in state.phases:
        for spec in phase.files:
            if state.file_statuses.get(spec.path) != "generating":
                continue
            path = root / spec.path
            if path.is_file() and spec.path not in changed:
                changed.append(spec.path)
            elif not path.is_file() and spec.path not in missing:
                missing.append(spec.path)

    if changed and not force:
        names = ", ".join(sorted(changed))
        raise StateError(
            "Generated files were modified outside FastChimera: " + names + ". "
            "Review those changes, then use `fast-chimera resume --force` to regenerate them "
            "and their dependent files from the approved blueprint."
        )

    invalidated = set(changed) | set(missing)
    if not invalidated:
        return []

    dependents: dict[str, set[str]] = {}
    for phase in state.phases:
        for spec in phase.files:
            for dependency in spec.depends_on:
                dependents.setdefault(dependency, set()).add(spec.path)

    queue = list(invalidated)
    while queue:
        current = queue.pop()
        for dependent in dependents.get(current, set()):
            if dependent not in invalidated:
                invalidated.add(dependent)
                queue.append(dependent)

    for phase in state.phases:
        affected = {spec.path for spec in phase.files} & invalidated
        if not affected:
            continue
        phase.completed_files = [path for path in phase.completed_files if path not in affected]
        phase.status = "planned"
        for path in affected:
            state.file_statuses[path] = "pending"
            if path in missing:
                state.file_hashes.pop(path, None)

    message = "Resume invalidated files and dependent outputs: " + ", ".join(sorted(invalidated))
    state.add_warning(message)
    return sorted(invalidated)
