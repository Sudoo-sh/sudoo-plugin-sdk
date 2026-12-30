"""Tests of colour plugins: the format's checks, and that the package holds data only."""

from __future__ import annotations

import json
from typing import Any

import pytest

from sudoo_plugin_sdk.colours import ColoursRefused, parse_colours
from sudoo_plugin_sdk.manifest import load_manifest
from sudoo_plugin_sdk.package import collect
from sudoo_plugin_sdk.validate import validate
from tests.conftest import ProjectFactory

THEME = {"tint": 0.5, "glow": 0, "button": 1, "glass": 0.5}
COLOURS = {"format": 1, "name": {"en": "Evening", "ar": "مساء"}, "dark": THEME, "light": THEME}


def test_a_description_is_read_as_it_is() -> None:
    """Test: a good description comes back unchanged, with and without the optional fields."""
    whole = COLOURS | {"accent": "#1d4ed8", "place": "end", "description": {"en": "Blue", "ar": "أزرق"}}
    for given in (COLOURS, whole):
        assert parse_colours(json.dumps(given).encode()) == given


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"format": 2}, "not a format"),
        ({"css": "body{}"}, "unknown fields: css"),
        ({"accent": "var(--x)"}, "must be a colour"),
        ({"place": "left"}, "must be one of"),
        ({"dark": THEME | {"tint": 1.1}}, "from 0 to 1"),
        ({"dark": THEME | {"glow": True}}, "from 0 to 1"),
        ({"light": {"tint": 0.5}}, "lacks button, glass, glow"),
    ],
)
def test_anything_else_is_refused(changes: dict[str, Any], message: str) -> None:
    """Test: unknown fields, numbers out of range and values that are not colours are refused."""
    with pytest.raises(ColoursRefused, match=message):
        parse_colours(json.dumps(COLOURS | changes).encode())


def test_a_large_or_broken_file_is_refused() -> None:
    """Test: the size is limited, and the file must be JSON."""
    with pytest.raises(ColoursRefused, match="larger than 4 KB"):
        parse_colours(b" " * 5000)
    with pytest.raises(ColoursRefused, match="not valid JSON"):
        parse_colours(b"{")


def test_the_starter_packs_data_only(make_project: ProjectFactory) -> None:
    """Test: a new colour plugin validates without warnings, and its package has no code."""
    project = make_project("colours")
    report = validate(project)
    assert (report.errors, report.warnings) == ([], [])
    names = set(collect(project, load_manifest(project)).files)
    assert names == {"manifest.json", "assets/colours.json", "README.md", "CHANGELOG.md", "LICENSE.md"}


def test_what_runs_and_other_files_are_refused(make_project: ProjectFactory) -> None:
    """Test: permissions, code, styles and pictures are refused."""
    errors = validate(make_project("colours", permissions=["docker"])).errors
    assert any("a colour plugin is data only: remove permissions" in error for error in errors)
    project = make_project("colours", long_description_file="README.md", icon=None)
    (project / "assets" / "style.css").write_text("a{}")
    (project / "src").mkdir()
    errors = validate(project).errors
    assert any("assets/style.css is not used" in error for error in errors)
    assert any("A colour plugin is data only: remove src/" in error for error in errors)


def test_the_description_is_checked(make_project: ProjectFactory) -> None:
    """Test: a project with a bad or missing description does not validate."""
    project = make_project("colours")
    description = project / "assets" / "colours.json"
    description.write_text(json.dumps(COLOURS | {"accent": "red"}))
    assert any("assets/colours.json: colours.accent" in error for error in validate(project).errors)
    description.unlink()
    assert any("A colour plugin needs assets/colours.json" in error for error in validate(project).errors)
