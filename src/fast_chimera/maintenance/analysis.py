from __future__ import annotations

from collections import defaultdict, deque
from importlib.util import resolve_name
from pathlib import Path
from typing import Any

from fast_chimera.analysis.scanner import ProjectScanner


def _resolve_import(imported: str, current_module: str) -> str:
    if not imported.startswith("."):
        return imported
    package = current_module.rpartition(".")[0]
    if not package:
        return imported.lstrip(".")
    try:
        return resolve_name(imported, package)
    except ImportError:
        return imported.lstrip(".")


def analyze_project(root: str | Path) -> dict[str, Any]:
    summary = ProjectScanner(root).scan()
    modules = summary.modules
    edges = []
    graph: dict[str, set[str]] = defaultdict(set)
    known = {m.module: m.path for m in modules}

    def find_module_path(import_name: str) -> str | None:
        matches = [name for name in known if import_name == name or import_name.startswith(name + ".")]
        return known[max(matches, key=len)] if matches else None
    for module in modules:
        for imported in module.imports:
            normalized = _resolve_import(imported, module.module)
            target = find_module_path(normalized)
            if target and target != module.path:
                graph[module.path].add(target)
                edges.append({"from": module.path, "to": target, "import": imported})
    cycles = []
    seen_cycles = set()
    for start in graph:
        stack = [(start, [start])]
        while stack:
            node, path = stack.pop()
            for nxt in graph.get(node, set()):
                if nxt == start and len(path) > 1:
                    cycle = path + [start]
                    canonical = tuple(sorted(set(cycle)))
                    if canonical not in seen_cycles:
                        seen_cycles.add(canonical)
                        cycles.append(cycle)
                elif nxt not in path and len(path) < 12:
                    stack.append((nxt, path + [nxt]))
    findings = []
    for skipped_path in summary.skipped:
        findings.append({"severity": "warning", "code": "PYTHON_PARSE_ERROR", "file": skipped_path, "message": "Python module could not be parsed and was excluded from the dependency graph."})
    for module in modules:
        if len(module.imports) > 25:
            findings.append({"severity": "warning", "code": "HIGH_IMPORT_COUNT", "file": module.path, "message": f"Module has {len(module.imports)} imports."})
        if len(module.functions) + len(module.classes) > 50:
            findings.append({"severity": "info", "code": "LARGE_MODULE", "file": module.path, "message": "Module contains more than 50 top-level symbols."})
    for cycle in cycles:
        findings.append({"severity": "warning", "code": "CIRCULAR_IMPORT", "file": cycle[0], "message": " -> ".join(cycle)})
    score = max(0, 100 - sum(20 if f["severity"] == "warning" else 5 for f in findings))
    return {"framework": "Python / FastAPI-oriented", "files_analyzed": len(modules), "skipped": summary.skipped, "nodes": len(modules), "edges": edges, "cycles": cycles, "findings": findings, "score": score}


def impact_project(root: str | Path, target: str) -> dict[str, Any]:
    base = Path(root).resolve()
    path = (base / target).resolve()
    if base not in path.parents or not path.is_file() or path.suffix != ".py":
        raise ValueError("Target must be an existing Python file inside the project.")
    summary = ProjectScanner(base).scan()
    relative_target = path.relative_to(base).as_posix()
    target_module = next((m.module for m in summary.modules if (base / m.path).resolve() == path), None)
    if not target_module:
        raise ValueError("Target could not be parsed as a Python module.")
    dependents: dict[str, set[str]] = defaultdict(set)
    for module in summary.modules:
        for imported in module.imports:
            name = _resolve_import(imported, module.module)
            matches = [m for m in summary.modules if name == m.module or name.startswith(m.module + ".")]
            dependency = max(matches, key=lambda item: len(item.module)).path if matches else None
            if dependency:
                dependents[dependency].add(module.path)
    direct = sorted(dependents.get(relative_target, set()))
    transitive = set()
    queue = deque(direct)
    while queue:
        current = queue.popleft()
        for dependent in dependents.get(current, set()):
            if dependent != target and dependent not in transitive and dependent not in direct:
                transitive.add(dependent)
                queue.append(dependent)
    risk_score = min(100, len(direct) * 15 + len(transitive - set(direct)) * 5 + (20 if path.name in {"main.py", "app.py", "__init__.py"} else 0))
    risk = "critical" if risk_score >= 70 else "high" if risk_score >= 40 else "medium" if risk_score >= 15 else "low"
    tests = [m.path for m in summary.modules if "test" in Path(m.path).name.lower() and (Path(m.path).stem in {path.stem, f"test_{path.stem}"})]
    return {"target": relative_target, "module": target_module, "files_scanned": len(summary.modules), "direct_dependents": direct, "transitive_dependents": sorted(transitive - set(direct)), "affected_tests": tests, "risk": risk, "risk_score": risk_score}
