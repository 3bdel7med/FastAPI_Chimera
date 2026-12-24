## 0.6.2 - Blueprint dependency classification fix

- Fixed blueprint planning so standard-library and third-party imports are not misclassified as generated project files.
- Preserved validation for missing project-local dependencies and inferred dependencies from project-local imports only.
- Added regression tests for external imports and missing internal dependencies.

## 0.6.1 - CLI entry-point hotfix

- Fixed the `fast-chimera` console-script target to resolve `fast_chimera.cli.app:app` directly, avoiding the package/module name collision that caused `TypeError: 'module' object is not callable`.
- Added a regression test for the Typer application entry point.

# Changelog

## 0.5.0 — HTTP API

- Added an optional FastAPI/uvicorn HTTP server, started with `fast-chimera serve`.
- Added HTTP endpoints for build, add, scan, resume, status and explicit pytest runs.
- Added browser ZIP upload into a configured workspace with path/symlink checks and archive limits.
- Added asynchronous in-process jobs with pollable events and WebSocket progress streaming.
- Added optional bearer-token authentication and configurable CORS origins.
- Kept the existing CLI commands available.
- Added API integration documentation and API-focused tests.
- Added `CheckResult.return_code` so API test responses can expose the actual process exit code.

## [0.6.0] - 2026-12-24

### Added
- Python-native architecture analysis and direct/transitive change-impact analysis.
- Safe local snapshots with list, diff, restore, recovery snapshots, and rollback.
- Project validation for Python syntax with opt-in pytest and Ruff checks.
- Explicit project intelligence indexing command and HTTP endpoint.
- AI-assisted `fix` and `refactor` workflows using the existing phased engine, with pre-operation snapshots and automatic recovery attempts on failure.
- CLI parity commands: `fix`, `refactor`, `analyze`, `impact`, `snapshot`, `rollback`, `validate`, `index`, and `ai models/test`.
- HTTP maintenance endpoints for fix/refactor, analyze/impact, validation/indexing, snapshots/rollback, and AI diagnostics.

### Compatibility
- Existing Build, Add, Resume, Scan, Status, Shift, Serve, and existing API routes remain in place.
- API version and package version advanced to 0.6.0.
