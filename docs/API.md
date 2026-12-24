# FastChimera HTTP API

The HTTP API is an optional adapter over the existing FastChimera planning and build engine. The CLI remains supported.

## Start

```bash
pip install -e ".[api]"
export GEMINI_API_KEY="..."
export CHIMERA_API_WORKSPACE="./chimera-workspace"
export CHIMERA_API_TOKEN="use-a-long-random-secret"
export CHIMERA_API_CORS_ORIGINS="http://localhost:5173"
fast-chimera serve --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765/docs` for the interactive OpenAPI reference. Project paths are workspace-relative and cannot escape `CHIMERA_API_WORKSPACE`.

## Endpoints

| Method | Path | Behavior |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/v1/projects/upload?project_name=my-api` | Upload a ZIP project (multipart field `archive`, max 50 MB) |
| POST | `/v1/build` | Queue a new project build |
| POST | `/v1/add` | Queue a feature addition |
| POST | `/v1/scan` | Scan and index an existing project |
| POST | `/v1/resume` | Resume a saved build/add |
| POST | `/v1/status` | Read the saved build state |
| POST | `/v1/test` | Explicitly run pytest |
| GET | `/v1/jobs/{id}` | Read job status |
| GET | `/v1/jobs/{id}/events?after=0&wait=20` | Poll job events |
| WS | `/v1/ws/jobs/{id}?token=...` | Stream live job events |

All `/v1` HTTP routes require `Authorization: Bearer <token>` when `CHIMERA_API_TOKEN` is configured. The WebSocket uses the `token` query parameter because browser WebSocket APIs do not allow arbitrary authorization headers.

## Upload then add a feature

```bash
curl -X POST "http://127.0.0.1:8765/v1/projects/upload?project_name=existing-api" \
  -H "Authorization: Bearer $CHIMERA_API_TOKEN" \
  -F "archive=@existing-api.zip"

curl -X POST http://127.0.0.1:8765/v1/add \
  -H "Authorization: Bearer $CHIMERA_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"project_path":"existing-api","prompt":"Add phone number to user registration"}'
```

## Build

```bash
curl -X POST http://127.0.0.1:8765/v1/build \
  -H "Authorization: Bearer $CHIMERA_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"prompt":"Build a task management API with users and projects","project_name":"task-api","run_tests":false}'
```

Build, add and resume return HTTP `202` with a job ID. Poll `/v1/jobs/{id}` for state or subscribe to `/v1/ws/jobs/{id}` for events such as `phase_started`, `file_started`, `file_done`, `check`, `warning`, `job_succeeded` and `job_failed`.

## Browser example

```ts
const API = "http://127.0.0.1:8765";
const token = import.meta.env.VITE_CHIMERA_API_TOKEN;

export async function addFeature(projectPath: string, prompt: string) {
  const response = await fetch(`${API}/v1/add`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ project_path: projectPath, prompt }),
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json(); // { job: { id, status, ... }, events_url }
}
```

Do not expose a production API token in a public browser bundle. For a deployed Vue app, call Chimera through a backend you control or use a short-lived user-scoped credential. Keep the API bound to localhost for local development; remote binding requires `CHIMERA_API_TOKEN`.

## Operational limits in this release

- Job records and live events are held in API-process memory; restarting the server loses job history, although the generated project state remains on disk and can be resumed.
- Run one API worker/process. Multi-worker job coordination and a durable queue are not implemented yet.
- The API runs generated-project checks using the Python environment hosting the API. Project-specific virtualenv provisioning is not part of this release.
- Generated code may be imported or executed by validation and tests. Only operate on projects and prompts you trust; keep the API private and authenticated.
