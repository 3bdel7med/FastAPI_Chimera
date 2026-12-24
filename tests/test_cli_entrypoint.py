"""Regression coverage for the installed console-script entry point."""

from fast_chimera.cli.app import app


def test_console_entrypoint_target_is_typer_app():
    # The pyproject script must resolve to this callable Typer instance, not
    # the fast_chimera.cli.app Python module object.
    assert callable(app)
    assert hasattr(app, "registered_commands")
