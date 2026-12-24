from __future__ import annotations

import ast
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from fast_chimera.analysis.file_discovery import find_python_files


def validate_project(root: str | Path, *, run_tests: bool = False, run_ruff: bool = False) -> dict[str, Any]:
    base = Path(root).resolve()
    syntax_errors = []
    for absolute, relative in find_python_files(base):
        try:
            ast.parse(absolute.read_text(encoding="utf-8"), filename=str(relative))
        except (SyntaxError, UnicodeDecodeError) as exc:
            syntax_errors.append({"file": relative.as_posix(), "error": str(exc)})
    checks: list[dict[str, Any]] = [{"name": "python_syntax", "ok": not syntax_errors, "errors": syntax_errors}]
    if run_ruff:
        if shutil.which("ruff"):
            result = subprocess.run(["ruff", "check", "."], cwd=base, capture_output=True, text=True, timeout=120)
            checks.append({"name": "ruff", "ok": result.returncode == 0, "output": (result.stdout + result.stderr)[-12000:]})
        else:
            checks.append({"name": "ruff", "ok": False, "skipped": True, "output": "ruff executable is not installed"})
    if run_tests:
        result = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=base, capture_output=True, text=True, timeout=300)
        checks.append({"name": "pytest", "ok": result.returncode == 0, "return_code": result.returncode, "output": (result.stdout + result.stderr)[-20000:]})
    return {"ok": all(item["ok"] for item in checks), "checks": checks}
