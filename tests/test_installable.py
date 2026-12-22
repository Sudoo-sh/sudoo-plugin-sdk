"""What a panel refuses because of a plugin's dependencies, and what `validate` says about it."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from sudoo_plugin_sdk import __version__
from sudoo_plugin_sdk.installable import dependency_errors
from sudoo_plugin_sdk.plugins import FailureErrorCode, FailureHelperError, TokenUsage
from sudoo_plugin_sdk.validate import validate


def _project(*dependencies: str, more: str = "") -> dict[str, str]:
    listed = ", ".join(f'"{one}"' for one in dependencies)
    return {"pyproject.toml": f'[project]\nname = "x"\ndependencies = [{listed}]\n{more}'}


@pytest.mark.parametrize(
    "files",
    [
        {},
        _project(),
        _project("sudoo-plugin-sdk"),
        _project("Sudoo_Plugin.SDK >=0.2.0, <1.0.0"),
        _project("sudoo-plugin-sdk~=0.2.0", more='[dependency-groups]\ndev = ["pytest"]\n'),
        {"requirements.txt": "# nothing\n\n"},
    ],
)
def test_what_a_panel_accepts(files: dict[str, str]) -> None:
    """The SDK alone, in every spelling the panel reads."""
    assert dependency_errors(files, "0.2.0") == []


@pytest.mark.parametrize(
    ("files", "message"),
    [
        (_project("sudoo-plugin-sdk>=0.2.0,<1.0"), "three numbers"),
        (_project("sudoo-plugin-sdk>=0.3.0,<1.0.0"), "leaves out this SDK"),
        (_project("sudoo-plugin-sdk[test]>=0.2.0"), "without extras"),
        (_project("sudoo-plugin-sdk>=0.2.0; python_version>'3'"), "environment marker"),
        (_project("requests"), "accepts only sudoo-plugin-sdk"),
        (_project(more='[project.optional-dependencies]\ntest = ["pytest"]\n'), "dependency-groups"),
        ({"requirements.txt": "requests==2.0\n"}, "installs none"),
        ({"pyproject.toml": "["}, "cannot be read"),
    ],
)
def test_what_a_panel_refuses(files: dict[str, str], message: str) -> None:
    """Each refusal is one sentence that says what to change."""
    errors = dependency_errors(files, "0.2.0")
    assert len(errors) == 1 and message in errors[0]


def test_validate_reports_them_as_errors(make_project: Callable[..., Path]) -> None:
    """`sudoo-plugin validate` uses the same rule."""
    project = make_project("notification")
    assert validate(project).ok
    path = project / "pyproject.toml"
    path.write_text(path.read_text().replace("<1.0.0", "<1.0", 1))
    assert any("three numbers" in error for error in validate(project).errors)


def test_a_failed_question_can_say_what_it_used() -> None:
    """The error carries the tokens, or None."""
    code: FailureErrorCode = "provider_refused"
    assert FailureHelperError(code).usage is None
    assert FailureHelperError(code, usage=TokenUsage(7, 3)).usage == TokenUsage(7, 3)
    assert __version__ == "0.2.0"
