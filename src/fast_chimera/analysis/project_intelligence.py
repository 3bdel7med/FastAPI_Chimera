"""Incremental project index and deterministic, dependency-aware context retrieval.

The first version deliberately uses local lexical/structural retrieval: it has no network calls,
embedding API key, or mandatory vector-store dependency. The retriever interface can be upgraded
with embeddings later without changing callers.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from fast_chimera.analysis.scanner import ProjectScanner

_TOKEN_RE = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")


class ProjectIntelligence:
    INDEX_PATH = Path(".fast-chimera/project-index.json")

    def __init__(self, project_root: str | Path, *, max_files: int = 8, max_context_chars: int = 18000) -> None:
        self.root = Path(project_root).resolve()
        self.max_files = max_files
        self.max_context_chars = max_context_chars

    @property
    def index_path(self) -> Path:
        return self.root / self.INDEX_PATH

    def refresh(self) -> dict[str, Any]:
        """Scan current Python files and persist a compact, versioned index."""
        summary = ProjectScanner(self.root).scan()
        previous = self._load_raw()
        previous_files = previous.get("files", {})
        files: dict[str, Any] = {}
        changed = 0
        unchanged = 0
        for module in summary.modules:
            old = previous_files.get(module.path, {})
            if old.get("content_hash") == module.content_hash:
                unchanged += 1
            else:
                changed += 1
            files[module.path] = {
                "module": module.module,
                "description": module.description,
                "content_hash": module.content_hash,
                "imports": module.imports,
                "exports": module.exports,
                "functions": module.functions,
                "classes": [{"name": c.name, "kind": c.kind, "bases": c.bases, "fields": c.fields} for c in module.classes],
                "routes": [{"method": r.method, "path": r.path, "function": r.function} for r in module.routes],
                "routers": module.routers,
            }
        payload = {"schema_version": 1, "root": str(self.root), "files": files, "skipped": summary.skipped}
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.index_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.index_path)
        return {"files": len(files), "changed": changed, "unchanged": unchanged, "skipped": len(summary.skipped), "index": str(self.index_path)}

    def build_context(self, request: str, *, target_path: str | None = None) -> str:
        """Return a bounded prompt context with selected file summaries and their source."""
        data = self._load_raw()
        if not data.get("files"):
            self.refresh()
            data = self._load_raw()
        records: dict[str, dict[str, Any]] = data.get("files", {})
        selected = self._select_files(request, records, target_path)
        if not selected:
            return "PROJECT INDEX: no relevant Python modules were identified."

        sections = ["PROJECT INTELLIGENCE (selected relevant modules; source is current on-disk code):"]
        used = sum(map(len, sections))
        for path in selected:
            record = records[path]
            file_path = (self.root / path).resolve()
            if self.root not in file_path.parents or not file_path.is_file():
                continue
            source = file_path.read_text(encoding="utf-8", errors="replace")
            block = (
                f"\n\nFILE: {path}\nDESCRIPTION: {record.get('description', '')}\n"
                f"IMPORTS: {', '.join(record.get('imports', []))}\n"
                f"EXPORTS: {', '.join(record.get('exports', []))}\n"
                f"CLASSES: {json.dumps(record.get('classes', []), ensure_ascii=False)}\n"
                f"ROUTES: {json.dumps(record.get('routes', []), ensure_ascii=False)}\n"
                f"SOURCE:\n```python\n{source}\n```"
            )
            if used + len(block) > self.max_context_chars:
                remaining = self.max_context_chars - used
                if remaining > 500:
                    sections.append(block[:remaining] + "\n[truncated by Project Intelligence context budget]")
                break
            sections.append(block)
            used += len(block)
        sections.append("Use these files as evidence, not as permission to rewrite unrelated modules. Ask for additional context only when a dependency is missing.")
        return "".join(sections)

    def _select_files(self, request: str, records: dict[str, dict[str, Any]], target_path: str | None) -> list[str]:
        query_tokens = self._tokens(request)
        if not query_tokens:
            query_tokens = {"app"}
        module_to_path = {r.get("module"): p for p, r in records.items()}
        reverse: dict[str, set[str]] = defaultdict(set)
        scores: dict[str, float] = {}
        for path, record in records.items():
            imports = record.get("imports", [])
            for imported in imports:
                normalized = imported.lstrip(".")
                for module, imported_path in module_to_path.items():
                    if normalized == module or normalized.startswith(module + ".") or module.startswith(normalized + "."):
                        reverse[imported_path].add(path)
            searchable = " ".join([
                path, record.get("module", ""), record.get("description", ""),
                " ".join(record.get("imports", [])), " ".join(record.get("exports", [])),
                " ".join(record.get("functions", [])),
                " ".join(c.get("name", "") + " " + " ".join(c.get("fields", [])) for c in record.get("classes", [])),
                " ".join(r.get("path", "") + " " + r.get("function", "") for r in record.get("routes", [])),
            ])
            tokens = self._tokens(searchable)
            overlap = len(query_tokens & tokens)
            score = overlap / max(1, len(query_tokens))
            if any(t in path.lower() for t in query_tokens):
                score += 0.35
            if target_path and path == target_path:
                score += 10
            if path.startswith("tests/"):
                score *= 0.65
            scores[path] = score

        ranked = sorted((p for p, score in scores.items() if score > 0), key=lambda p: (-scores[p], p))
        if target_path and target_path in records and target_path not in ranked:
            ranked.insert(0, target_path)
        chosen = ranked[: self.max_files]
        # Include one-hop local dependencies and dependents when capacity remains.
        for path in list(chosen):
            record = records[path]
            for imported in record.get("imports", []):
                normalized = imported.lstrip(".")
                candidate = module_to_path.get(normalized)
                if candidate and candidate not in chosen and len(chosen) < self.max_files:
                    chosen.append(candidate)
            for dependent in sorted(reverse.get(path, set())):
                if dependent not in chosen and len(chosen) < self.max_files:
                    chosen.append(dependent)
        return chosen

    @staticmethod
    def _tokens(value: str) -> set[str]:
        raw = {token.lower() for token in _TOKEN_RE.findall(value) if len(token) > 2}
        # A small deterministic synonym bridge helps natural-language requests match code names.
        aliases = {
            "registration": {"register", "auth"}, "register": {"registration", "auth"},
            "authentication": {"auth", "login", "register"}, "user": {"account"},
            "phone_number": {"phone", "number"}, "profile": {"user", "account"},
        }
        expanded = set(raw)
        for token in raw:
            expanded.update(aliases.get(token, set()))
        return expanded

    def _load_raw(self) -> dict[str, Any]:
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            if data.get("schema_version") == 1 and data.get("root") == str(self.root):
                return data
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
        return {"schema_version": 1, "root": str(self.root), "files": {}}
