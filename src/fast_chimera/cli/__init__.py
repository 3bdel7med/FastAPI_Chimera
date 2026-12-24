"""CLI package with lazy app loading so library/API imports stay side-effect free."""

from __future__ import annotations

from typing import Any

__all__ = ["app"]


def __getattr__(name: str) -> Any:
    if name == "app":
        from fast_chimera.cli.app import app

        return app
    raise AttributeError(name)
