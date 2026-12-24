import pytest
from typer.testing import CliRunner

pytest.importorskip("fastapi")

from fast_chimera.cli import dependencies  # noqa: E402
from fast_chimera.cli.app import app as cli_app  # noqa: E402
from fast_chimera.config import get_settings  # noqa: E402

from .fakes import FakeLlm  # noqa: E402

runner = CliRunner()


@pytest.fixture(autouse=True)
def fake_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    get_settings.cache_clear()
    monkeypatch.setattr(dependencies, "create_llm_client", lambda settings: FakeLlm())


def test_help_works_without_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    result = runner.invoke(cli_app, ["--help"])
    assert result.exit_code == 0 and "build" in result.output


def test_dry_run_shows_features_and_roadmap_and_writes_nothing(tmp_path):
    out = tmp_path / "shop"
    result = runner.invoke(cli_app, ["build", "mini", "marketplace", "--dry-run", "--yes", "-o", str(out)])
    assert result.exit_code == 0, result.output
    assert "Vendor registration" in result.output and "Roadmap: 2 phases" in result.output
    assert not out.exists()


def test_interactive_exclusion_and_full_build_then_status_and_scan(tmp_path):
    out = tmp_path / "shop"
    # exclude module 2 (Products), drop optional features, confirm the build
    result = runner.invoke(cli_app, ["build", "mini marketplace", "-o", str(out), "--no-verify"], input="2\nn\ny\n")
    assert result.exit_code == 0, result.output
    assert (out / "app/main.py").exists() and (out / ".fast-chimera/state.json").exists()

    status = runner.invoke(cli_app, ["status", str(out)])
    assert status.exit_code == 0 and "phases complete" in status.output

    scan = runner.invoke(cli_app, ["scan", str(out)])
    assert "/health" in scan.output


def test_refuses_to_build_into_a_non_empty_directory(tmp_path):
    (tmp_path / "keep.txt").write_text("x")
    result = runner.invoke(cli_app, ["build", "x", "--yes", "-o", str(tmp_path)])
    assert "Vendor registration" not in result.output  # rejected before any planning happened
    assert result.exit_code == 1 and "not empty" in " ".join(result.output.split())


def test_missing_api_key_gives_friendly_error(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    result = runner.invoke(cli_app, ["build", "x", "--yes"])
    assert result.exit_code == 1 and "GEMINI_API_KEY" in result.output


def test_build_from_json_spec_dry_run(tmp_path):
    spec = tmp_path / "frontend-contract.json"
    spec.write_text('{"project":{"name":"shop-api"},"endpoints":[{"name":"List products","method":"GET","path":"/api/products"}]}', encoding="utf-8")
    out = tmp_path / "generated-shop"
    result = runner.invoke(cli_app, ["build", "--spec", str(spec), "--dry-run", "--yes", "-o", str(out)])
    assert result.exit_code == 0, result.output
    assert "Roadmap" in result.output
    assert not out.exists()


def test_build_rejects_invalid_json_spec(tmp_path):
    spec = tmp_path / "broken.json"
    spec.write_text('{not-json', encoding="utf-8")
    result = runner.invoke(cli_app, ["build", "--spec", str(spec), "--yes"])
    assert result.exit_code != 0
    assert "Invalid JSON" in result.output


def test_build_requires_prompt_or_spec():
    result = runner.invoke(cli_app, ["build"])
    assert result.exit_code != 0
    assert "Provide a project description" in result.output


def test_build_runs_final_pytest_only_when_test_flag_is_given(tmp_path, monkeypatch):
    from fast_chimera.verification.results import CheckResult
    from fast_chimera.verification.verifier import ProjectVerifier

    calls = []

    def fake_pytest(self, paths=None):
        calls.append(paths)
        return CheckResult(ok=True, output="1 passed")

    monkeypatch.setattr(ProjectVerifier, "run_pytest", fake_pytest)
    out = tmp_path / "shop-with-tests"
    result = runner.invoke(cli_app, ["build", "mini marketplace", "--yes", "--no-verify", "--test", "-o", str(out)])

    assert result.exit_code == 0, result.output
    assert calls == [None]  # exactly one full-suite run, not one run per phase
    assert "final pytest" in result.output
