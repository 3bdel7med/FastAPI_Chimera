from __future__ import annotations

import typer


def serve(
    host: str = typer.Option("127.0.0.1", help="Bind address. Use 0.0.0.0 only behind a trusted network/proxy."),
    port: int = typer.Option(8765, min=1, max=65535),
    reload: bool = typer.Option(False, "--reload", help="Enable development auto-reload."),
) -> None:
    """Start the optional FastChimera HTTP API server."""
    try:
        from fast_chimera.api.server import serve as run_server
    except ImportError as exc:
        raise typer.BadParameter('API dependencies missing. Install with: pip install "fast-chimera[api]"') from exc
    run_server(host=host, port=port, reload=reload)
