from __future__ import annotations

import json

from fast_chimera.analysis.project_intelligence import ProjectIntelligence
from fast_chimera.analysis.scanner import ProjectScanner


def make_project(root):
    (root / "app/models").mkdir(parents=True)
    (root / "app/schemas").mkdir(parents=True)
    (root / "app/api").mkdir(parents=True)
    (root / "app/services").mkdir(parents=True)
    (root / "app/models/user.py").write_text(
        '"""User ORM model and account fields."""\nclass User(Base):\n    id: int\n    email: str\n', encoding="utf-8"
    )
    (root / "app/schemas/user.py").write_text(
        '"""User request and response schemas."""\nfrom pydantic import BaseModel\nclass UserCreate(BaseModel):\n    email: str\n', encoding="utf-8"
    )
    (root / "app/api/auth.py").write_text(
        '"""Authentication API routes."""\nfrom app.schemas.user import UserCreate\nfrom app.services.auth import register_user\nrouter = APIRouter()\n@router.post("/register")\ndef register(data: UserCreate):\n    return register_user(data)\n', encoding="utf-8"
    )
    (root / "app/services/auth.py").write_text(
        '"""Authentication and registration business logic."""\ndef register_user(data):\n    return data\n', encoding="utf-8"
    )
    (root / "app/services/billing.py").write_text(
        '"""Billing and invoice processing."""\ndef create_invoice():\n    pass\n', encoding="utf-8"
    )


def test_scanner_indexes_imports_exports_descriptions_and_hashes(tmp_path):
    make_project(tmp_path)
    summary = ProjectScanner(tmp_path).scan()
    auth = next(module for module in summary.modules if module.path == "app/api/auth.py")
    assert "app.schemas.user" in auth.imports
    assert "register" in auth.exports
    assert "Authentication API routes" in auth.description
    assert len(auth.content_hash) == 64


def test_project_intelligence_persists_incremental_index_and_selects_relevant_source(tmp_path):
    make_project(tmp_path)
    intelligence = ProjectIntelligence(tmp_path, max_files=5)
    first = intelligence.refresh()
    second = intelligence.refresh()
    assert first["files"] == 5
    assert second["unchanged"] == 5
    stored = json.loads((tmp_path / ".fast-chimera/project-index.json").read_text(encoding="utf-8"))
    assert stored["schema_version"] == 1

    context = intelligence.build_context("Add phone_number to user registration")
    assert "app/models/user.py" in context
    assert "app/schemas/user.py" in context
    assert "app/api/auth.py" in context
    assert "class User(Base)" in context
    assert "app/services/billing.py" not in context


def test_project_intelligence_respects_context_budget_and_ignores_missing_target(tmp_path):
    make_project(tmp_path)
    intelligence = ProjectIntelligence(tmp_path, max_files=8, max_context_chars=1800)
    intelligence.refresh()
    context = intelligence.build_context("user registration", target_path="missing.py")
    assert len(context) <= 2200
    assert "PROJECT INTELLIGENCE" in context


def test_add_generation_context_contains_only_relevant_current_source(tmp_path):
    from fast_chimera.analysis.scanner import ProjectScanner
    from fast_chimera.engine.context_factory import ContextFactory
    from fast_chimera.planning.schemas import FeatureCatalog, Roadmap
    from fast_chimera.state.factory import create_initial_state
    from tests.fakes import CATALOG

    make_project(tmp_path)
    catalog = FeatureCatalog.model_validate(CATALOG)
    roadmap = Roadmap.model_validate({"phases": [{"name": "auth", "goal": "extend registration"}]}).renumbered()
    state = create_initial_state("add phone_number to user registration", catalog, roadmap, "add")
    context = ContextFactory(ProjectScanner(tmp_path), tmp_path).create(state, state.phases[0])

    assert "FILE: app/api/auth.py" in context.project_symbols
    assert "FILE: app/models/user.py" in context.project_symbols
    assert "class User(Base)" in context.project_symbols
    assert "FILE: app/services/billing.py" not in context.project_symbols
