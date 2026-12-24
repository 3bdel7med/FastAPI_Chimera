# FastChimera

Describe a FastAPI product in one sentence, review the feature catalog the AI proposes, and let it build the project **phase by phase**—planned in small steps, checked lightly during generation, and resumable at any point.

```console
$ fast-chimera build "multi vendor e-commerce store with products, categories, cart, orders, and user authentication"
```

---

## How It Works

1. **Feature Discovery.** A single LLM call decomposes your one-sentence prompt into a structured, prioritized feature catalog (`core`, `recommended`, `optional`) grouped by domain modules. You can exclude entire modules or drop optional features before a single line of code is written.
2. **Phased Roadmap.** A second call splits the approved scope into ordered phases (foundation first, ~8 files per phase).
3. **Project Architecture Blueprint.** Before generation, every phase is file-planned. Each file gets a purpose, dependency list, structured imports/exports, function and class interfaces, relationships, dependency-injection requirements, and consumer contracts. The complete blueprint is validated and shown for approval.
4. **Project Intelligence for Existing Projects.** `fast-chimera add` builds a local AST index of Python modules, imports, exports, classes, functions, and routes. It ranks relevant files for the request and injects only selected source files plus the live symbol index—not the whole project—into the LLM context. The index is saved under `.fast-chimera/project-index.json`.
5. **Contract-Aware Generation.** After approval, the blueprint is saved. Files are generated **one at a time** in dependency order, with the approved contract and direct dependency source injected into each prompt. Execution is checkpointed in batches and can resume from its manifest.
6. **Lightweight Checks During Generation.** Syntax checks run before writing, while import and SQLAlchemy mapper checks run after each generated batch. Full `pytest` is deliberately not run between phases.
7. **Opt-in Final Tests.** The complete generated-project test suite runs once, after all phases finish, only when the user explicitly passes `--test`.

A large 60-file codebase never hits the model as one massive request—it becomes ~10 focused phases. The architecture is agreed before code generation; each file is generated with its contract and checked through syntax and imports. Run the full test suite once at the end with `--test` when you want it.

---

## Real-World Run: Multi-Vendor E-Commerce API

Tested directly against the Gemini API with a single natural-language prompt:

```console
$ fast-chimera build "multi vendor e-commerce store with products, categories, cart, orders, and user authentication"
```

### Generated Catalog Summary (`50 features across 12 modules`)

From a one-line prompt, FastChimera produced a production-oriented domain breakdown covering:

| # | Module | Key Capabilities Generated | Priority Mix |
|---|---|---|---|
| **1** | **Authentication & Authorization** | User registration, JWT login/refresh, RBAC (`customer`, `vendor`, `admin`), bcrypt password reset, session revocation | 4 core, 1 recommended |
| **2** | **Vendor Onboarding & Management** | Vendor applications, admin approval workflow, store profile management, commission rules, vendor analytics | 3 core, 1 recommended, 1 optional |
| **3** | **Product Catalog & Inventory** | Vendor Product CRUD, SKU/size/color variants, real-time stock tracking, CSV/Excel bulk import, product moderation | 3 core, 2 recommended |
| **4** | **Category & Taxonomy** | Nested parent-child category trees, admin category CRUD, product tagging, category-specific attributes | 2 core, 1 recommended, 1 optional |
| **5** | **Search, Filtering & Pagination** | Full-text search, faceted filtering (price, category, vendor, rating), sorting, cursor/offset pagination | 3 core, 1 recommended |
| **6** | **Cart & Wishlist** | Persistent user carts, automatic multi-vendor cart grouping, pre-checkout stock validation, wishlists | 2 core, 2 recommended |
| **7** | **Orders & Checkout** | Master checkout with per-vendor **split order generation**, lifecycle states, vendor fulfillment dashboard, returns | 4 core, 1 recommended |
| **8** | **Payments & Financials** | Payment intent integration, async webhook handling, automatic platform commission & net payout calculation, refunds | 3 core, 2 recommended |
| **9** | **Reviews & Ratings** | Verified purchase product reviews, aggregate vendor store ratings, moderation, vendor replies | 2 recommended, 2 optional |
| **10** | **Shipping & Fulfillment** | Vendor shipping profiles (flat/weight/free), checkout shipping rate calculation, carrier tracking numbers | 3 recommended |
| **11** | **Promotions & Discounts** | Global and vendor-specific coupon codes, expiration/usage limits, split checkout discount application | 3 recommended |
| **12** | **Notifications & Communication** | Transactional email alerts, in-app notification center, buyer-to-vendor messaging | 1 recommended, 2 optional |

> **Interactive Scope Control:** Before generating files, FastChimera prompts you to exclude modules by number or trim optional features—letting you start lean (e.g., Core Auth + Catalog + Cart + Orders) and expand later via `fast-chimera add`.

---

## Installation

```bash
pip install -e ".[dev]"
export GEMINI_API_KEY="your_api_key_here"   # or place inside a .env file in your working directory
```

---

## CLI Commands

| Command | Description |
|---|---|
| `fast-chimera build "<idea>"` | Scaffold and build a new FastAPI project from scratch (`-o DIR`, `--dry-run`, `-y`, `--batch-size N`, `--test`, `--no-verify`, `--install`, `--force`, `--verbose`) |
| `fast-chimera resume [DIR]` | Resume from the saved manifest; `--force` regenerates externally modified files and their dependents; `--test` runs the full suite after resume |
| `fast-chimera add "<feature>"` | Extend an existing FastAPI project using the same phased engine |
| `fast-chimera scan [DIR]` | Inspect models/routes and refresh the local Project Intelligence index (`--json` supported) |
| `fast-chimera shift [DIR]` | Extract a framework-neutral structural fingerprint (`fast-chimera.shift.json`) and optionally POST it to a target server (`-o FILE`, `--server URL`, `--no-send`, `-v`) |
| `fast-chimera status [DIR]` | View phase-by-phase build progress |

> **Tip:** Run with `--dry-run` first to inspect the complete file-level architecture without writing files. Add `--verbose` to see functions, classes, relationships, dependency injection and contracts for each file.

Run the full generated-project test suite once after generation with:

```bash
fast-chimera build "multi vendor e-commerce store" --test
```

Without `--test`, Chimera still performs lightweight syntax and import checks, but does not launch `pytest`. `--no-verify` disables the lightweight import checks; it does not enable or disable the opt-in `--test` flag. If the requested final suite fails, the command exits with an error; after fixing the issue, use `fast-chimera resume <project-dir> --test` to rerun it.


### Project Intelligence for `add`

When extending an existing project, Chimera does not send the whole repository to the LLM. It
creates/refreshes `.fast-chimera/project-index.json` with AST-derived module metadata, hashes,
imports, exports, classes, functions, and routes. A local lexical + dependency-graph retriever
selects the most relevant files and includes their current source in a bounded context. The index
is a cache; source code is always read from disk before prompt construction. This initial release
does not call an embedding API or require a vector database.

```bash
fast-chimera scan ./my-api       # inspect and refresh the index
fast-chimera add "add phone number to user registration" --path ./my-api
```

---

## What Gets Generated

* **Deterministic Security & Core Scaffold:** Written without LLM guesswork—includes `app/main.py`, typed settings, SQLAlchemy 2.0 session & `Base`, password hashing, JWT helpers, and `pytest` fixtures backed by an in-memory database.
* **Domain Layers:** Modular `app/models/`, `app/schemas/`, `app/services/`, `app/routers/`, and matching test suites in `tests/`.
* **AST-Safe Router Wiring:** Routers are automatically registered in `app/main.py` using LibCST (idempotent, formatting-preserved).
* **Documentation & Reproducible Environment:** Generates `FEATURES.md`, manages an isolated `.venv` inside the output project, and pins approved dependencies in `requirements.txt`.

---

## Package Vetting & Isolation

Every generated project gets its own `.venv` so your global Python environment and FastChimera's environment stay clean:

```
Feature Catalog -> Roadmap -> PyPI Package Vetting -> Single Confirmation
               -> Scaffold + .venv + Baseline Install -> Phased Generation & Verification
```

* **Baseline Stack:** Core packages (`fastapi`, `sqlalchemy`, `pyjwt`, `pytest`, etc.) are installed automatically upon confirmation.
* **PyPI Safety Checks:** Extra model-suggested packages are verified on PyPI for existence, release history, age, and prebuilt wheel availability. Invented or wheel-less packages are rejected automatically.
* **Binary-Only Installs:** Approved extra packages are installed with `--only-binary=:all:` and recorded in `requirements.txt`.
* **Non-Interactive Runs (`-y`):** Passing `-y` never auto-approves unknown third-party packages; explicitly whitelist them with repeatable `--allow-package NAME` flags.
* **Fast / Lightweight Mode:** Use `--no-install` and `--no-verify` when running in constrained environments (such as lightweight servers or CI runners) where you only want source file generation.

---

## `shift`: Portable Project Fingerprinting

```console
$ fast-chimera shift                      # generates fast-chimera.shift.json and sends if SHIFT_SERVER_URL is configured
$ fast-chimera shift ./my-api --no-send   # generates local fingerprint file only
```

`shift` performs pure static AST analysis (never imports or executes target code) to export a compact JSON schema (`schema_version: 1`) capturing:
* **Tables & Columns:** Types, primary/foreign keys, `on_delete` rules, unique constraints, indexes, and pivot tables.
* **Relations:** `belongs_to`, `has_one`, `has_many`, and `many_to_many` mappings.
* **Endpoints:** Full resolved router paths, HTTP methods, handlers, parameters, request/response models, status codes, and WebSockets.
* **Guards & Middleware:** Router/endpoint `Depends(...)` scopes and global middleware.

**Receiver Contract:**
```http
POST <SHIFT_SERVER_URL>
Content-Type: application/json
Authorization: Bearer <SHIFT_API_TOKEN>
Idempotency-Key: <content_sha256>
X-FastChimera-Content-SHA256: <content_sha256>
```
See `examples/shift_receiver.py` for a ready-to-run reference server.

---

## Configuration

| Variable | Default | Description |
|---|---|---|
| `GEMINI_API_KEY` | *required* | Google Gemini API key |
| `CHIMERA_GEMINI_MODEL` | `gemini-3.5-flash-lite` | Target Gemini model name |
| `CHIMERA_RETRY_ATTEMPTS` | `4` | Exponential backoff retries on `429`/`5xx`/network errors |
| `CHIMERA_BATCH_SIZE` | `4` | Generated files per verification checkpoint |
| `CHIMERA_REPAIR_ATTEMPTS` | `2` | Automated self-repair attempts per failing check |
| `CHIMERA_TIMEOUT` | `120` | LLM request timeout in seconds |
| `CHIMERA_TEMPERATURE` | `0.2` | Sampling temperature |
| `SHIFT_SERVER_URL` | *unset* | Destination endpoint for `fast-chimera shift` (`https` required except localhost) |
| `SHIFT_API_TOKEN` | *unset* | Bearer token for `shift` uploads |
| `SHIFT_TIMEOUT` | `30` | `shift` upload timeout in seconds |
| `SHIFT_RETRY_ATTEMPTS` | `3` | Retry count for `shift` uploads |
| `SHIFT_ALLOW_INSECURE` | `false` | Allow plain `http` for non-local `SHIFT_SERVER_URL` |

---

## Architecture & Safety

```
cli ──▶ engine ──▶ generation ──▶ planning ──▶ llm ──▶ core
          ├──▶ verification · injection · analysis · state · scaffold
shift ──▶ analysis · core
```

* **Path Sandboxing:** Generated files are restricted to relative `.py` paths inside `app/` and `tests/`; path traversal, symlink escapes, and scaffold overwrites are blocked. Existing files are backed up under `.fast-chimera/backups/`.
* **Secret Isolation:** `GEMINI_API_KEY` is passed via request headers and stripped from verification subprocess environments.
* **Modular Codebase:** Enforced via `tests/test_architecture.py` (strict package dependency rules and 200-line module limits).

---

## Scope & Current Boundaries

* **Backend REST API Focus:** Generates FastAPI backends, SQLAlchemy models, Pydantic schemas, services, routers, and `pytest` suites. Frontend UIs, Alembic migration scripts, and live payment gateway credentials are outside the automated generation scope.
* **Static Analysis Boundaries (`shift`):** Dynamically constructed routes/tables and `add_api_route(...)` calls are flagged under `unresolved` in the shift fingerprint.
* **Human Review Recommended:** Always review generated pricing, permissions, and financial ledger logic before production deployment.

---

## Roadmap

* Automated multi-project benchmark suite tracking import and `pytest` pass rates across domains.
* Alembic database migration generation and async SQLAlchemy 2.0 support.
* Pluggable LLM provider adapters via `core/interfaces.LlmClient`.

### Build from a JSON project contract

If your frontend tooling exports a JSON contract (for example, endpoint names, HTTP methods,
paths, request/response schemas, authentication requirements, and a project fingerprint),
you can use it as the input to `build` instead of writing a natural-language project prompt:

```bash
fast-chimera build --spec ./frontend-contract.json --output ./generated-backend
```

You can review the generated feature catalog and roadmap without writing files:

```bash
fast-chimera build --spec ./frontend-contract.json --dry-run --yes
```

The JSON root must be an object and the file must be valid UTF-8 JSON (up to 2 MB). The
contract is intentionally extensible: additional exporter-specific fields are preserved and
provided to the planner. FastChimera treats the contract as the source of truth, plans a
matching backend, and flags ambiguities rather than assuming missing endpoint details. Use
`--yes` to skip interactive feature selection and confirmation, just as with prompt-based builds.

A sample contract is available at `examples/contracts/frontend-contract.example.json`.

## Approved architecture blueprint and resumable builds

A `build` now plans the complete file architecture before writing generated code. After feature discovery and roadmap planning, Chimera plans each phase's files and records each file's purpose, dependencies, imports, exports, functions, classes, relationships, dependency-injection requirements, and consumer contracts. It validates duplicate paths, circular dependencies, and dependencies that point into later phases, then displays the blueprint for review.

After approval, the project stores:

- `.fast-chimera/project_blueprint.json` — the approved project-wide file architecture and generation contracts.
- `.fast-chimera/manifest.json` — resumable execution state, including phase plans, completed files, hashes, and warnings. `.fast-chimera/state.json` is retained as a compatibility copy for existing workflows.

The file generator and repairer receive the approved contract for each file. `resume` restores the saved phase/file plan rather than asking the LLM to invent a new plan. The manifest records per-file states (`pending`, `generating`, `generated`, `validated`, `failed`, `skipped`) and content hashes. Resume checks those hashes; missing files and their transitive dependents are regenerated, while externally modified generated files require explicit `--force`. Generated code is still checked by the import, syntax, repair, and test pipeline; an architecture blueprint improves consistency but cannot mathematically guarantee bug-free code.

## HTTP API (optional)

The CLI remains fully available. To control the same Chimera engine from a Vue/Nuxt app or browser-based dashboard, install the optional API dependencies and start the HTTP server:

```bash
pip install -e ".[api]"
export GEMINI_API_KEY="your_api_key_here"
export CHIMERA_API_WORKSPACE="./chimera-workspace"
# Recommended when the server is reachable by other machines:
export CHIMERA_API_TOKEN="replace-with-a-long-random-secret"
export CHIMERA_API_CORS_ORIGINS="http://localhost:5173"
fast-chimera serve --host 127.0.0.1 --port 8765
```

The API intentionally restricts project paths to `CHIMERA_API_WORKSPACE`; clients pass workspace-relative paths such as `my-existing-api`, not arbitrary machine paths. The API allows common local Vue dev-server origins by default; set `CHIMERA_API_CORS_ORIGINS` to your exact frontend origins in other environments. Keep the server bound to localhost unless it is protected by a trusted reverse proxy and bearer token; binding to a non-local interface is refused unless `CHIMERA_API_TOKEN` is set. Jobs run asynchronously and expose progress events over WebSocket or a pollable events endpoint.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Health check |
| `POST` | `/v1/build` | Start a new project build |
| `POST` | `/v1/projects/upload` | Upload an existing project ZIP from the browser |
| `POST` | `/v1/add` | Add a feature to an existing project |
| `POST` | `/v1/scan` | Scan a project and refresh Project Intelligence |
| `POST` | `/v1/resume` | Resume a saved build/add operation |
| `POST` | `/v1/status` | Read the saved Chimera build state |
| `POST` | `/v1/test` | Explicitly run the project's pytest suite |
| `GET` | `/v1/jobs/{job_id}` | Read job status/result |
| `GET` | `/v1/jobs/{job_id}/events?after=0&wait=20` | Poll progress events |
| `WS` | `/v1/ws/jobs/{job_id}` | Stream live progress events |

Example build request:

```http
POST /v1/build
Content-Type: application/json
Authorization: Bearer <CHIMERA_API_TOKEN>

{
  "prompt": "A multi-vendor e-commerce API with authentication, products and orders",
  "project_name": "marketplace-api",
  "run_tests": false
}
```

Example add request:

```json
{
  "project_path": "marketplace-api",
  "prompt": "Add phone number to user registration"
}
```

The API is an optional adapter around the existing Planner, Project Intelligence, BuildEngine and ProjectVerifier; it does not replace or fork the CLI workflow. Job records are currently in-memory and are lost if the API process restarts. Run one API process for this initial local-development release; durable multi-worker job execution is a later production-hardening step.


For endpoint payloads, browser integration, ZIP upload and job-event examples, see [docs/API.md](docs/API.md).

## Maintenance command suite (v0.6)

FastChimera now includes a Python-native maintenance toolset. Existing `build`, `add`, `resume`, `scan`, `status`, `shift`, and `serve` commands remain available.

```bash
# Deterministic local analysis and project checks
fast-chimera analyze --json
fast-chimera impact app/api/routes/users.py --json
fast-chimera validate --tests --ruff
fast-chimera index --top-k 12

# Safe project snapshots and recovery
fast-chimera snapshot create --label "before-auth-refactor"
fast-chimera snapshot list
fast-chimera snapshot diff <snapshot-id>
fast-chimera snapshot restore <snapshot-id> --yes
fast-chimera rollback <snapshot-id> --yes

# AI-assisted maintenance (uses the configured Gemini provider)
fast-chimera fix "Resolve the failing authentication imports"
fast-chimera refactor app/services/auth.py "Separate token validation from persistence"
fast-chimera ai models
fast-chimera ai test
```

`fix` and `refactor` run through the existing phased generation engine and create an operation snapshot first. If generation fails, FastChimera attempts to restore the pre-operation state and creates a recovery snapshot before restoration. `refactor` performs dependency-impact analysis first; critical-impact changes require explicit confirmation (`--yes` to confirm non-interactively). These commands are AI-assisted changes, not a guarantee of correctness: review the diff and run `validate --tests` before shipping.

Snapshot data is stored locally under `.fast-chimera/snapshots/`. It excludes VCS metadata, virtual environments, caches, dependency folders, symlinks, and its own snapshot store. Validation always checks Python syntax; pytest and Ruff are opt-in and are never installed or executed implicitly.

### HTTP maintenance API

The API adds `POST /v1/fix`, `POST /v1/refactor`, `POST /v1/analyze`, `POST /v1/impact`, `POST /v1/validate`, `POST /v1/index`, `POST /v1/rollback`, `GET/POST /v1/snapshots`, snapshot diff/restore routes, and `GET/POST /v1/ai/models` and `/v1/ai/test`. Long-running AI operations return the same job/event envelope as Build and Add. Set `CHIMERA_API_TOKEN` in deployed environments to require bearer authentication.
