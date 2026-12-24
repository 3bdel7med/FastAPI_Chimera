from __future__ import annotations

import os

import uvicorn


def serve(host: str = "127.0.0.1", port: int = 8765, reload: bool = False) -> None:
    """Start the optional FastChimera HTTP API server."""
    if host not in {"127.0.0.1", "localhost", "::1"} and not os.getenv("CHIMERA_API_TOKEN"):
        raise RuntimeError("Refusing to expose the API on a non-local interface without CHIMERA_API_TOKEN.")
    uvicorn.run("fast_chimera.api.app:app", host=host, port=port, reload=reload)
