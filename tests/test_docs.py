"""The README names everything the code offers, and its tables agree with the code."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from sudoo_plugin_sdk.cli import parser
from sudoo_plugin_sdk.groups import EXTRA_GROUPS, GROUPS
from sudoo_plugin_sdk.manifest import PERMISSIONS, PLUGIN_TYPES

ROOT = Path(__file__).resolve().parent.parent


def _readme() -> str:
    """Read README.md.

    Returns:
        The text of the README.
    """
    return (ROOT / "README.md").read_text(encoding="utf-8")


def test_every_plugin_type_and_permission_is_named() -> None:
    """Test: each plugin type and permission appears in code font."""
    readme = _readme()
    for name in (*PLUGIN_TYPES, *PERMISSIONS):
        assert f"`{name}`" in readme, f"README does not name {name}"


def test_every_group_and_interface_is_named() -> None:
    """Test: each entry-point group and its interface appears in the README."""
    readme = _readme()
    for group in (*GROUPS, *EXTRA_GROUPS.values()):
        assert f"`{group.name}`" in readme, f"README does not name the group {group.name}"
        assert group.interface in readme, f"README does not name the interface {group.interface}"


def test_group_table_matches_the_code() -> None:
    """Test: the Panel and Required permissions columns of the group table match the groups."""
    readme = _readme()
    rows = {}
    for line in readme.splitlines():
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line)]  # a pipe escaped with a backslash is text
        if len(cells) >= 6 and re.fullmatch(r"`sudoo\.\w+`", cells[2]):
            rows[cells[2].strip("`")] = (cells[-3], cells[-2])
    for group in (*GROUPS, *EXTRA_GROUPS.values()):
        panel, needs = rows[group.name]
        assert (panel == "today") == group.available, f"{group.name}: Panel column is wrong"
        for permission in group.needs:
            assert f"`{permission}`" in needs, f"{group.name}: required permission {permission} is missing"


def test_every_command_and_option_is_named() -> None:
    """Test: each command, and each of its options, appears in the README."""
    readme = _readme()
    commands = next(a for a in parser()._actions if a.dest == "command").choices
    assert isinstance(commands, dict), "the parser has no sub-commands"
    for name, sub in commands.items():
        assert f"sudoo-plugin {name}" in readme, f"README does not name the command {name}"
        for action in sub._actions:
            for flag in action.option_strings:
                if flag not in ("-h", "--help"):
                    assert flag in readme, f"README does not name {flag} of {name}"


def test_readme_version_is_the_package_version() -> None:
    """Test: the version in the facts table and in the examples is the one in pyproject.toml."""
    readme = _readme()
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert f"version {version}" in readme
