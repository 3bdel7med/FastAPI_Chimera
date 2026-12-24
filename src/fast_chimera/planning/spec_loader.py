"""Load and normalize an external JSON project contract for `build --spec`."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


MAX_SPEC_BYTES = 2 * 1024 * 1024


class ProjectSpecError(ValueError):
    """Raised when an input project specification cannot be used."""


def load_project_spec(path: Path) -> tuple[dict[str, Any], str]:
    """Read a JSON object and return it with a stable, prompt-friendly representation.

    The schema is intentionally extensible: frontend exporters can include endpoint
    contracts, auth requirements, naming conventions, and project fingerprints without
    requiring a FastChimera release for every additional metadata field.
    """
    source = path.expanduser()
    if not source.exists() or not source.is_file():
        raise ProjectSpecError(f"JSON spec file does not exist or is not a file: {source}")
    try:
        size = source.stat().st_size
        if size > MAX_SPEC_BYTES:
            raise ProjectSpecError(f"JSON spec is too large ({size} bytes). Maximum: {MAX_SPEC_BYTES} bytes.")
        raw = source.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ProjectSpecError(f"Could not read JSON spec: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProjectSpecError(f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ProjectSpecError("The JSON spec root must be an object (not an array or scalar).")
    if not data:
        raise ProjectSpecError("The JSON spec object is empty.")

    # Keep the original structure and field names intact; do not silently discard
    # exporter-specific metadata that may be important to planning.
    normalized = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)
    request = (
        "Build a FastAPI backend project using the following structured frontend/backend contract. "
        "Treat this JSON as the source of truth. Implement backend endpoints and data models that "
        "match the endpoint names, HTTP methods, paths, request/response shapes, authentication, "
        "and project fingerprint where provided. Do not invent frontend pages or UI code. "
        "Identify missing or ambiguous contract details in the plan instead of silently assuming them.\n\n"
        "PROJECT CONTRACT JSON:\n```json\n" + normalized + "\n```"
    )
    return data, request
