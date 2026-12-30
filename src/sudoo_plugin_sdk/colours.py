"""Colour plugins: the description in assets/colours.json, and the checks it must pass.

A colour plugin is data only: a name, at most one colour, and four numbers from 0 to 1 for each theme. It holds no CSS;
the panel works out every colour itself and keeps text readable. `parse_colours` applies the rules the panel applies when
it installs one (its src/sudoo/colour_plugins/format.py). Keep this module in step with the panel's.
"""

from __future__ import annotations

import json
from typing import Any

from sudoo_plugin_sdk.effect import (
    EffectRefused,
    _both,
    _colour,
    _constant,
    _format,
    _number,
    _object,
    _one_of,
    _pairs,
    _text,
)

FORMAT = 1  # the version of the format the panel reads
MAX_BYTES = 4 * 1024  # of the description
DESCRIPTION = "assets/colours.json"  # where the description is in the package
PLACES = ("start", "center", "end")
PARTS = ("tint", "glow", "button", "glass")

# The same refusal as an effect's: the text says which part is not acceptable and why.
ColoursRefused = EffectRefused


def _theme(where: str, value: Any) -> dict[str, Any]:
    """Check the four numbers of one theme."""
    return _object(where, value, dict.fromkeys(PARTS, _number(0, 1)), {})


def parse_colours(data: bytes) -> dict[str, Any]:
    """Read and check a description.

    Args:
        data: The bytes of assets/colours.json.

    Returns:
        The description, checked.

    Raises:
        ColoursRefused: When any part of it is not right; the message names the part.
    """
    if len(data) > MAX_BYTES:
        raise ColoursRefused(f"The description is larger than {MAX_BYTES // 1024} KB.")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)
    except EffectRefused:
        raise
    except (ValueError, RecursionError):
        raise ColoursRefused("The description is not valid JSON.") from None
    return check_colours(value)


def check_colours(value: Any) -> dict[str, Any]:
    """Check a description already read from JSON.

    Args:
        value: The value.

    Returns:
        The description, checked.

    Raises:
        ColoursRefused: When any part of it is not right; the message names the part.
    """
    if isinstance(value, dict) and "format" in value:
        _format("format", value["format"])  # first: a newer format is said to be newer, not full of mistakes
    return _object(
        "colours",
        value,
        {"format": _format, "name": _both(_text(60), ("en", "ar")), "dark": _theme, "light": _theme},
        {"description": _both(_text(200), ("en", "ar")), "accent": _colour, "place": _one_of(*PLACES)},
    )
