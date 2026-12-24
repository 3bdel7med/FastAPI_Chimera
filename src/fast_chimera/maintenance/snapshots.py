from __future__ import annotations

import difflib
import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EXCLUDED = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".tox"}


class SnapshotError(ValueError):
    pass


class SnapshotService:
    """Local, atomic-ish snapshots. Snapshot data lives outside captured project files."""

    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).resolve()
        if not self.root.is_dir():
            raise SnapshotError(f"Project directory does not exist: {self.root}")
        self.store = self.root / ".fast-chimera" / "snapshots"

    def _files(self) -> list[Path]:
        result = []
        for path in self.root.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(self.root)
            if any(part in EXCLUDED for part in relative.parts) or relative.parts[:2] == (".fast-chimera", "snapshots"):
                continue
            if path.name.startswith(".env") or path.suffix.lower() in {".pem", ".key", ".p12", ".pfx"} or path.name.lower() in {"id_rsa", "id_ed25519"}:
                continue
            if path.is_symlink():
                continue
            result.append(path)
        return sorted(result)

    def create(self, label: str = "Manual snapshot", kind: str = "manual") -> dict[str, Any]:
        snapshot_id = uuid.uuid4().hex[:16]
        created = datetime.now(timezone.utc).isoformat()
        self.store.mkdir(parents=True, exist_ok=True)
        target = self.store / snapshot_id
        staging = self.store / f".tmp-{snapshot_id}"
        staging.mkdir(parents=True, exist_ok=False)
        records = []
        try:
            for source in self._files():
                rel = source.relative_to(self.root)
                destination = staging / "files" / rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
                records.append({"path": rel.as_posix(), "size": source.stat().st_size})
            manifest = {"schema_version": 1, "id": snapshot_id, "label": label, "kind": kind, "created_at": created, "files": records}
            (staging / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            staging.replace(target)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return manifest

    def list(self) -> list[dict[str, Any]]:
        if not self.store.exists():
            return []
        items = []
        for manifest_path in self.store.glob("*/manifest.json"):
            try:
                items.append(json.loads(manifest_path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        return sorted(items, key=lambda item: item.get("created_at", ""), reverse=True)

    def load(self, snapshot_id: str) -> tuple[dict[str, Any], Path]:
        if not snapshot_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for ch in snapshot_id):
            raise SnapshotError("Invalid snapshot ID.")
        folder = self.store / snapshot_id
        manifest_path = folder / "manifest.json"
        if not manifest_path.is_file():
            raise SnapshotError(f"Snapshot not found: {snapshot_id}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("id") != snapshot_id or manifest.get("schema_version") != 1:
            raise SnapshotError("Snapshot manifest is invalid or unsupported.")
        return manifest, folder / "files"

    def diff(self, snapshot_id: str) -> list[dict[str, str]]:
        manifest, saved = self.load(snapshot_id)
        before = {item["path"] for item in manifest.get("files", [])}
        after = {p.relative_to(self.root).as_posix() for p in self._files()}
        changes = []
        for rel in sorted(before | after):
            old_path, new_path = saved / rel, self.root / rel
            old = old_path.read_text(encoding="utf-8", errors="replace").splitlines(True) if old_path.is_file() else []
            new = new_path.read_text(encoding="utf-8", errors="replace").splitlines(True) if new_path.is_file() else []
            if old == new:
                continue
            status = "added" if not old else "deleted" if not new else "modified"
            diff = "".join(difflib.unified_diff(old, new, fromfile=f"snapshot/{rel}", tofile=f"current/{rel}"))
            changes.append({"path": rel, "status": status, "diff": diff})
        return changes

    def restore(self, snapshot_id: str) -> dict[str, Any]:
        manifest, saved = self.load(snapshot_id)
        recovery = self.create(f"Recovery before restore {snapshot_id}", kind="recovery")
        target_paths = {item["path"] for item in manifest.get("files", [])}
        current_paths = {p.relative_to(self.root).as_posix() for p in self._files()}
        # Restore into a staging directory, then replace individual files. Never touch excluded folders.
        for rel in sorted(current_paths - target_paths):
            target = (self.root / rel).resolve()
            if self.root not in target.parents:
                raise SnapshotError("Unsafe path in current project.")
            target.unlink(missing_ok=True)
        for rel in sorted(target_paths):
            source = (saved / rel).resolve()
            target = (self.root / rel).resolve()
            if saved.resolve() not in source.parents or self.root not in target.parents:
                raise SnapshotError("Snapshot contains an unsafe path.")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        return {"restored": len(target_paths), "recovery_snapshot": recovery["id"]}
