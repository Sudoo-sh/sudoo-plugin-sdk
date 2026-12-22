"""What a panel refuses to install because of the packages a plugin asks for.

The panel installs no other Python packages: a plugin uses the standard library and this SDK. It reads the SDK's
version range with its own small parser, so a few spellings that Python's tools accept are refused. The rule is here once:
`sudoo-plugin validate` uses it, and a test of the panel checks that both decide the same.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping

from sudoo_plugin_sdk.manifest import SPECIFIER_RE, satisfies

# The SDK's own distribution name: the one dependency a plugin may have.
SDK_DIST = "sudoo-plugin-sdk"
# Compiled pattern of a requirement without extras or an environment marker: a name and an optional version range.
_REQUIREMENT_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*((?:[<>=!~][^;]*)?)\s*$")


def dependency_errors(files: Mapping[str, str], sdk: str) -> list[str]:
    """Find what makes a panel refuse a package because of its dependencies.

    Args:
        files: The texts of the package's top-level pyproject.toml and requirements*.txt, by name.
        sdk: The SDK version of the panel.

    Returns:
        One sentence for each problem; empty when a panel with this SDK accepts the dependencies.
    """
    errors: list[str] = []
    if "pyproject.toml" in files:
        try:
            project = tomllib.loads(files["pyproject.toml"]).get("project", {})
        except tomllib.TOMLDecodeError as error:
            return [f"pyproject.toml cannot be read: {error}"]
        if project.get("optional-dependencies"):
            errors.append(
                "pyproject.toml has [project.optional-dependencies]: the panel refuses the package. Use "
                "[dependency-groups] for what you need while developing."
            )
        for requirement in project.get("dependencies") or []:
            if problem := _requirement_error(str(requirement), sdk):
                errors.append(problem)
    for name, text in sorted(files.items()):
        if name.startswith("requirements") and name.endswith(".txt"):
            lines = [line.strip() for line in text.splitlines()]
            if any(line and not line.startswith("#") for line in lines):
                errors.append(f"{name} asks for Python packages: the panel installs none. Leave the file out.")
    return errors


def _requirement_error(requirement: str, sdk: str) -> str | None:
    """Check one entry of [project] dependencies.

    Args:
        requirement: The entry, such as "sudoo-plugin-sdk>=0.2.0,<1.0.0".
        sdk: The SDK version of the panel.

    Returns:
        The problem, or None.
    """
    match = _REQUIREMENT_RE.match(requirement)
    if match is None or re.sub(r"[-_.]+", "-", match[1]).lower() != SDK_DIST:
        return (
            f"pyproject.toml depends on {requirement!r}: the panel accepts only {SDK_DIST}, without extras or an "
            "environment marker."
        )
    specifier = match[2].strip()
    if specifier and not SPECIFIER_RE.fullmatch(specifier):
        return (
            f"pyproject.toml asks for {SDK_DIST}{specifier}: the panel cannot read this range. Write every version with "
            "three numbers, for example >=0.2.0,<1.0.0."
        )
    if not satisfies(sdk, specifier):
        return f"pyproject.toml asks for {SDK_DIST}{specifier}, which leaves out this SDK ({sdk})."
    return None
