import pytest
from pydantic import ValidationError

from fast_chimera.planning.blueprint_repository import JsonBlueprintRepository
from fast_chimera.planning.schemas import ArchitecturePhase, ExportContract, FileSpec, ImportContract, PhaseOutline, ProjectBlueprint


def _blueprint(files_by_phase):
    phases = []
    for index, files in enumerate(files_by_phase, start=1):
        phases.append(ArchitecturePhase(phase=PhaseOutline(id=index, name=f"Phase {index}", goal="Implement"), files=files))
    return ProjectBlueprint(project_name="Shop", request="Build a shop", external_files=["app/main.py"], phases=phases)


def test_blueprint_rejects_duplicate_file_paths():
    file = FileSpec(path="app/models/user.py", purpose="User model")
    with pytest.raises(ValidationError, match="Duplicate planned file path"):
        _blueprint([[file], [file]])


def test_blueprint_rejects_circular_dependencies():
    a = FileSpec(path="app/services/a.py", purpose="A", depends_on=["app/services/b.py"])
    b = FileSpec(path="app/services/b.py", purpose="B", depends_on=["app/services/a.py"])
    with pytest.raises(ValidationError, match="Circular file dependency"):
        _blueprint([[a, b]])


def test_blueprint_rejects_dependency_on_later_phase():
    router = FileSpec(path="app/routers/users.py", purpose="Router", depends_on=["app/services/users.py"])
    service = FileSpec(path="app/services/users.py", purpose="Service")
    with pytest.raises(ValidationError, match="later phase"):
        _blueprint([[router], [service]])


def test_blueprint_repository_round_trips(tmp_path):
    blueprint = _blueprint([[FileSpec(
        path="app/models/user.py", purpose="User model", exports=[ExportContract(name="User", kind="class")],
        classes=["User(Base): user persistence model"], contracts=["id is an integer primary key"],
    )]])
    repository = JsonBlueprintRepository(tmp_path)
    repository.save(blueprint)
    loaded = repository.load()
    assert loaded.files[0].exports[0].name == "User"
    assert repository.path.name == "project_blueprint.json"


def test_blueprint_rejects_imported_symbol_missing_from_planned_provider():
    provider = FileSpec(path="app/services/auth.py", purpose="Auth service", exports=[ExportContract(name="login", kind="function")])
    consumer = FileSpec(path="app/routers/auth.py", purpose="Auth router", imports=[ImportContract(module="app.services.auth", symbols=["authenticate_user"])])
    with pytest.raises(ValidationError, match="does not export"):
        _blueprint([[provider, consumer]])


def test_blueprint_rejects_unknown_dependency_path():
    router = FileSpec(path="app/routers/users.py", purpose="Router", depends_on=["app/services/missing.py"])
    with pytest.raises(ValidationError, match="unknown file"):
        _blueprint([[router]])


def test_state_repository_writes_manifest_and_keeps_legacy_state(tmp_path):
    from fast_chimera.planning.schemas import FeatureCatalog, FeatureModule, PhaseOutline
    from fast_chimera.state.models import BuildState, PhaseState
    from fast_chimera.state.repository import JsonStateRepository

    state = BuildState(
        prompt="shop", catalog=FeatureCatalog(project_name="shop", modules=[FeatureModule(name="Core")]),
        phases=[PhaseState(outline=PhaseOutline(id=1, name="Core", goal="Core files"))],
        file_statuses={"app/models/user.py": "pending"},
    )
    repository = JsonStateRepository(tmp_path)
    repository.save(state)
    assert (tmp_path / ".fast-chimera" / "manifest.json").exists()
    assert (tmp_path / ".fast-chimera" / "state.json").exists()
    assert repository.load().file_statuses["app/models/user.py"] == "pending"


def test_resume_integrity_rejects_modified_generated_file_without_force(tmp_path):
    import hashlib

    from fast_chimera.planning.schemas import FeatureCatalog, FeatureModule, PhaseOutline
    from fast_chimera.state.integrity import reconcile_resume_state
    from fast_chimera.state.models import BuildState, PhaseState
    from fast_chimera.core.exceptions import StateError

    generated = tmp_path / "app" / "models" / "user.py"
    generated.parent.mkdir(parents=True)
    generated.write_text("class User: pass\n", encoding="utf-8")
    digest = hashlib.sha256(generated.read_bytes()).hexdigest()
    state = BuildState(
        prompt="shop", catalog=FeatureCatalog(project_name="shop", modules=[FeatureModule(name="Core")]),
        phases=[PhaseState(
            outline=PhaseOutline(id=1, name="Core", goal="Core files"),
            files=[FileSpec(path="app/models/user.py", purpose="User"), FileSpec(path="app/services/auth.py", purpose="Auth", depends_on=["app/models/user.py"])],
            completed_files=["app/models/user.py", "app/services/auth.py"], status="done",
        )],
        file_hashes={"app/models/user.py": digest},
    )
    generated.write_text("class User: changed = True\n", encoding="utf-8")
    with pytest.raises(StateError, match="resume --force"):
        reconcile_resume_state(tmp_path, state)


def test_resume_integrity_invalidates_transitive_dependents_with_force(tmp_path):
    import hashlib

    from fast_chimera.planning.schemas import FeatureCatalog, FeatureModule, PhaseOutline
    from fast_chimera.state.integrity import reconcile_resume_state
    from fast_chimera.state.models import BuildState, PhaseState

    paths = ["app/models/user.py", "app/services/auth.py", "app/routers/auth.py"]
    for relative in paths:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(relative, encoding="utf-8")
    hashes = {relative: hashlib.sha256((tmp_path / relative).read_bytes()).hexdigest() for relative in paths}
    state = BuildState(
        prompt="shop", catalog=FeatureCatalog(project_name="shop", modules=[FeatureModule(name="Core")]),
        phases=[PhaseState(
            outline=PhaseOutline(id=1, name="Core", goal="Core files"),
            files=[
                FileSpec(path=paths[0], purpose="User"),
                FileSpec(path=paths[1], purpose="Auth service", depends_on=[paths[0]]),
                FileSpec(path=paths[2], purpose="Auth router", depends_on=[paths[1]]),
            ], completed_files=paths.copy(), status="done",
        )], file_hashes=hashes,
    )
    (tmp_path / paths[0]).write_text("modified", encoding="utf-8")
    invalidated = reconcile_resume_state(tmp_path, state, force=True)
    assert invalidated == sorted(paths)
    assert state.phases[0].completed_files == []
    assert state.phases[0].status == "planned"
    assert all(state.file_statuses[path] == "pending" for path in paths)


def test_architecture_contract_validator_checks_exports_and_imports():
    from fast_chimera.generation.validators import ArchitectureContractValidator

    spec = FileSpec(
        path="app/routers/auth.py", purpose="Auth router",
        imports=[ImportContract(module="app.services.auth", symbols=["authenticate_user"])],
        exports=[ExportContract(name="router", kind="router")],
        functions=["login(payload: LoginRequest) -> TokenResponse"],
    )
    validator = ArchitectureContractValidator()
    good = """from app.services.auth import authenticate_user\nrouter = object()\ndef login(payload):\n    return authenticate_user(payload)\n"""
    bad = """from app.services.auth import login_user\ndef login_user(): ...\n"""
    assert validator.check(good, spec) == []
    problems = validator.check(bad, spec)
    assert any("Approved export `router`" in item for item in problems)
    assert any("Approved function `login`" in item for item in problems)
    assert any("authenticate_user" in item for item in problems)


def test_resume_integrity_detects_file_left_mid_generation(tmp_path):
    from fast_chimera.core.exceptions import StateError
    from fast_chimera.planning.schemas import FeatureCatalog, FeatureModule, PhaseOutline
    from fast_chimera.state.integrity import reconcile_resume_state
    from fast_chimera.state.models import BuildState, PhaseState

    relative = "app/services/payment.py"
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    path.write_text("# partially written or checkpoint not saved", encoding="utf-8")
    state = BuildState(
        prompt="shop", catalog=FeatureCatalog(project_name="shop", modules=[FeatureModule(name="Core")]),
        phases=[PhaseState(
            outline=PhaseOutline(id=1, name="Core", goal="Core files"),
            files=[FileSpec(path=relative, purpose="Payment service")], status="in_progress",
        )],
        file_statuses={relative: "generating"},
    )
    with pytest.raises(StateError, match="resume --force"):
        reconcile_resume_state(tmp_path, state)
    assert reconcile_resume_state(tmp_path, state, force=True) == [relative]


def test_blueprint_dependencies_ignore_third_party_imports_but_keep_project_imports():
    from fast_chimera.planning.blueprint import _project_file_dependencies

    spec = FileSpec(
        path="app/models/user.py",
        purpose="User model",
        depends_on=["sqlalchemy/orm.py", "app/models/base.py"],
        imports=[
            ImportContract(module="sqlalchemy.orm", symbols=["Mapped", "mapped_column"]),
            ImportContract(module="app.models.base", symbols=["Base"]),
        ],
    )

    assert _project_file_dependencies(spec, {"app", "tests"}) == [
        "app/models/base.py",
    ]


def test_blueprint_dependency_filter_does_not_hide_unknown_project_files():
    from fast_chimera.planning.blueprint import _project_file_dependencies

    spec = FileSpec(
        path="app/routers/users.py",
        purpose="Users router",
        depends_on=["app/services/missing.py", "sqlalchemy/orm.py"],
    )

    assert _project_file_dependencies(spec, {"app"}) == ["app/services/missing.py"]
