"""Visual effects: the description in assets/effect.json, and the checks it must pass.

An effect plugin is data only: numbers, colours, names and, when wanted, a few small PNG pictures. The panel has the
drawing engine; nothing in a description is ever run or put into a page. `parse_effect` and `check_png` apply the rules
the panel applies when it installs an effect (its src/sudoo/visual_effects/format.py), so an effect that passes here is
accepted there with the panel's usual limits. Keep this module in step with the panel's.
"""

from __future__ import annotations

import json
import re
import struct
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

FORMAT = 1  # the version of the format this panel reads
SHAPES = ("dot", "flake", "leaf", "petal", "streak", "star", "image")
CORNERS = ("top-start", "top-end", "bottom-start", "bottom-end")
THEMES = ("light", "dark")
MAX_LAYERS = 4
MAX_COLOURS = 6
HEIGHT = 5  # of a settled layer that names none, in the panel's engine
MAX_BYTES = 16 * 1024  # of the description itself
DESCRIPTION = "assets/effect.json"  # where the description is in the package

_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
_IMAGE = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}\.png")
_DAY = re.compile(r"(\d{2})-(\d{2})")
_DAYS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
_PNG = b"\x89PNG\r\n\x1a\n"
# the parts of a still picture; anything else (text, animation, colour profiles) is refused
_PNG_PARTS = {b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND", b"gAMA", b"sRGB", b"pHYs", b"cHRM", b"sBIT", b"bKGD"}


class EffectRefused(ValueError):
    """The description or a picture is not acceptable; the text says which part and why."""


@dataclass(frozen=True)
class Limits:
    """What a panel accepts; the defaults are the panel's usual VISUAL_EFFECTS_* settings.

    Attributes:
        density: The most falling particles per million square pixels of the window, all layers together.
        images: The most pictures.
        image_kb: The largest picture, in KB.
        image_px: The widest and tallest a picture may be, in pixels.
    """

    density: int = 160  # falling particles per million square pixels of the window, all layers together
    images: int = 4
    image_kb: int = 64
    image_px: int = 256


# The panel's usual limits.
USUAL_LIMITS = Limits()
# A check of one field: given where it is and its value, the value to keep; it raises EffectRefused.
Check = Callable[[str, Any], Any]


def _object(where: str, value: Any, required: Mapping[str, Check], optional: Mapping[str, Check]) -> dict[str, Any]:
    """Check an object: no unknown field, no missing one, and each field by its own check."""
    if not isinstance(value, dict):
        raise EffectRefused(f"{where} must be an object.")
    unknown = sorted(set(value) - set(required) - set(optional))
    if unknown:
        raise EffectRefused(f"{where} has unknown fields: {', '.join(unknown)[:200]}.")
    missing = sorted(set(required) - set(value))
    if missing:
        raise EffectRefused(f"{where} lacks {', '.join(missing)}.")
    checks = {**required, **optional}
    return {name: checks[name](f"{where}.{name}", given) for name, given in value.items()}


def _number(low: float, high: float) -> Check:
    """Make a check for a number in a range."""

    def check(where: str, value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise EffectRefused(f"{where} must be a number from {low:g} to {high:g}.")
        return value

    return check


def _range(low: float, high: float) -> Check:
    """Make a check for a pair of numbers, the lower one first."""
    number = _number(low, high)

    def check(where: str, value: Any) -> list[float]:
        if not isinstance(value, list) or len(value) != 2:
            raise EffectRefused(f"{where} must be [lowest, highest].")
        first, last = number(where, value[0]), number(where, value[1])
        if first > last:
            raise EffectRefused(f"{where} must start with the lower number.")
        return [first, last]

    return check


def _bool(where: str, value: Any) -> bool:
    """Check a true or false value."""
    if not isinstance(value, bool):
        raise EffectRefused(f"{where} must be true or false.")
    return value


def _one_of(*allowed: str) -> Check:
    """Make a check for one of some words."""

    def check(where: str, value: Any) -> str:
        if not isinstance(value, str) or value not in allowed:
            raise EffectRefused(f"{where} must be one of {', '.join(allowed)}.")
        return value

    return check


def _colour(where: str, value: Any) -> str:
    """Check a colour written as #rrggbb."""
    if not isinstance(value, str) or not _COLOUR.fullmatch(value):
        raise EffectRefused(f"{where} must be a colour such as #a1b2c3.")
    return value.lower()


def _colours(where: str, value: Any) -> list[str]:
    """Check a list of colours."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_COLOURS:
        raise EffectRefused(f"{where} must be a list of 1 to {MAX_COLOURS} colours.")
    return [_colour(where, item) for item in value]


def _text(most: int) -> Check:
    """Make a check for a text that is not empty and not too long."""

    def check(where: str, value: Any) -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > most or not value.isprintable():
            raise EffectRefused(f"{where} must be a text of 1 to {most} characters.")
        return value.strip()

    return check


def _both(check: Check, names: tuple[str, ...]) -> Check:
    """Make a check for an object with the same kind of value under each name."""
    return lambda where, value: _object(where, value, dict.fromkeys(names, check), {})


def _day(where: str, value: Any) -> str:
    """Check a day of the year written as MM-DD."""
    match = _DAY.fullmatch(value) if isinstance(value, str) else None
    if match is None or not 1 <= int(match[1]) <= 12 or not 1 <= int(match[2]) <= _DAYS[int(match[1]) - 1]:
        raise EffectRefused(f"{where} must be a day of the year as MM-DD.")
    return str(value)


def _image_name(where: str, value: Any) -> str:
    """Check the name of a picture in assets/."""
    if not isinstance(value, str) or not _IMAGE.fullmatch(value):
        raise EffectRefused(
            f"{where} must be the name of a .png file in assets/ (lower-case letters, digits, - and _)."
        )
    return value


def _format(where: str, value: Any) -> int:
    """Check the version of the format."""
    if type(value) is not int or value != FORMAT:
        raise EffectRefused(f"{where} {str(value)[:20]} is not a format this panel reads (it reads {FORMAT}).")
    return value


def _layer(where: str, value: Any) -> dict[str, Any]:
    """Check one kind of particle."""
    layer = _object(
        where,
        value,
        {
            "shape": _one_of(*SHAPES),
            "size": _range(0.5, 48),  # pixels across
            "speed": _range(2, 1200),  # pixels a second, downwards
            "density": _number(1, 400),  # particles per million square pixels
        },
        {
            "image": _image_name,
            "colours": _both(_colours, THEMES),
            "opacity": _range(0.05, 1),
            "sway": _number(0, 80),  # pixels a second, from side to side
            "wind": _range(-200, 200),  # pixels a second; the wind changes slowly between the two
            "spin": _range(-360, 360),  # degrees a second
        },
    )
    if (layer["shape"] == "image") != ("image" in layer):
        raise EffectRefused(f'{where}.image goes with the shape "image", and only with it.')
    if (layer["shape"] == "image") == ("colours" in layer):
        raise EffectRefused(f"{where}.colours is needed for a drawn shape, and not used for a picture.")
    return layer


def _layers(where: str, value: Any) -> list[dict[str, Any]]:
    """Check the list of particle kinds."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_LAYERS:
        raise EffectRefused(f"{where} must be a list of 1 to {MAX_LAYERS} kinds of particle.")
    return [_layer(f"{where}[{index}]", item) for index, item in enumerate(value)]


def _settle(where: str, value: Any) -> dict[str, Any]:
    """Check what settles on the edges of cards."""
    return _object(
        where,
        value,
        {"on": _bool},
        {
            "look": _one_of("layer", "pieces"),  # a soft layer, or the fallen particles themselves lying there
            "height": _number(1, 12),
            "colours": _both(_colours, THEMES),  # from the top of the layer to its foot
            "shadow": _both(_mark, THEMES),
            "deep": _deep,
        },
    )


def _deep(where: str, value: Any) -> dict[str, Any]:
    """Check a layer that gets deeper while it snows: how high in the end, and after how many minutes."""
    return _object(where, value, {"height": _number(4, 40), "minutes": _number(1, 240)}, {})


def _play(where: str, value: Any) -> dict[str, Any]:
    """Check what people may do with the deep layer; what is not named is not allowed."""
    return _object(where, value, {}, dict.fromkeys(("brush", "balls", "snowman"), _bool))


def _mark(where: str, value: Any) -> dict[str, Any]:
    """Check a colour with its strength."""
    return _object(where, value, {"colour": _colour, "strength": _number(0, 1)}, {})


def _corners(where: str, value: Any) -> list[str]:
    """Check the corners frost grows from."""
    if not isinstance(value, list) or not 1 <= len(value) <= 2 or any(not isinstance(item, str) for item in value):
        raise EffectRefused(f"{where} must be a list of 1 or 2 corners, the main one first.")
    if len(set(value)) != len(value):
        raise EffectRefused(f"{where} must not repeat a corner.")
    return [_one_of(*CORNERS)(where, item) for item in value]


def _growth(where: str, value: Any) -> dict[str, Any]:
    """Check what grows from the corners of cards."""
    part = _both(_mark, THEMES)
    return _object(
        where,
        value,
        {"on": _bool},
        {
            "corners": _corners,
            "extent": _number(0.1, 0.6),  # the share of the card's width it reaches
            "density": _number(0.1, 1.5),  # of the cracks and the crystals
            "sheen": part,
            "rim": part,
            "cracks": part,
            "crystals": part,
        },
    )


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build an object from JSON pairs, refusing a repeated name."""
    found = dict(pairs)
    if len(found) != len(pairs):
        raise EffectRefused("The description names a field twice.")
    return found


def _constant(name: str) -> Any:
    """Refuse NaN and Infinity."""
    raise EffectRefused(f"{name} is not a number the format allows.")


def parse_effect(data: bytes, limits: Limits = USUAL_LIMITS) -> dict[str, Any]:
    """Read and check a description.

    Args:
        data: The bytes of assets/effect.json.
        limits: What the panel accepts.

    Returns:
        The description, checked.

    Raises:
        EffectRefused: When any part of it is not right; the message names the part.
    """
    if len(data) > MAX_BYTES:
        raise EffectRefused(f"The description is larger than {MAX_BYTES // 1024} KB.")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)
    except EffectRefused:
        raise
    except (ValueError, RecursionError):
        raise EffectRefused("The description is not valid JSON.") from None
    return check_effect(value, limits)


def check_effect(value: Any, limits: Limits = USUAL_LIMITS) -> dict[str, Any]:
    """Check a description already read from JSON.

    Args:
        value: The value.
        limits: What the panel accepts.

    Returns:
        The description, checked.

    Raises:
        EffectRefused: When any part of it is not right; the message names the part.
    """
    if isinstance(value, dict) and "format" in value:
        _format("format", value["format"])  # first: a newer format is said to be newer, not full of mistakes
    effect = _object(
        "effect",
        value,
        {"format": _format, "name": _both(_text(60), ("en", "ar")), "particles": _layers},
        {
            "description": _both(_text(200), ("en", "ar")),
            "dates": lambda where, given: _object(where, given, {"from": _day, "to": _day}, {}),
            "settle": _settle,
            "growth": _growth,
            "play": _play,
        },
    )
    total = sum(layer["density"] for layer in effect["particles"])
    if total > limits.density:
        raise EffectRefused(f"Too many particles: {total:g} per million pixels; this panel accepts {limits.density}.")
    settle, growth = effect.get("settle"), effect.get("growth")
    if settle and settle["on"] and settle.get("look", "layer") == "layer" and "colours" not in settle:
        raise EffectRefused("effect.settle.colours is needed for a layer.")
    deep = settle.get("deep") if settle and settle["on"] else None
    if settle and "deep" in settle:
        if settle.get("look", "layer") != "layer":
            raise EffectRefused('effect.settle.deep goes with the look "layer", and only with it.')
        if settle["deep"]["height"] < settle.get("height", HEIGHT):
            raise EffectRefused("effect.settle.deep.height must not be lower than effect.settle.height.")
    play = effect.get("play", {})
    if any(play.values()) and deep is None:
        raise EffectRefused("effect.play needs effect.settle.deep, with settle on: it is played with that snow.")
    if play.get("snowman") and not play.get("balls"):
        raise EffectRefused("effect.play.snowman needs effect.play.balls.")
    if growth and growth["on"] and not {"sheen", "rim", "cracks", "crystals"} & set(growth):
        raise EffectRefused("effect.growth is on but has no sheen, rim, cracks or crystals.")
    if len(image_names(effect)) > limits.images:
        raise EffectRefused(f"The effect uses more than {limits.images} pictures.")
    return effect


def image_names(effect: Mapping[str, Any]) -> list[str]:
    """List the pictures a checked description uses.

    Args:
        effect: The description.

    Returns:
        Their file names in assets/, sorted.
    """
    return sorted({layer["image"] for layer in effect["particles"] if "image" in layer})


def check_png(name: str, data: bytes, limits: Limits = USUAL_LIMITS) -> None:
    """Refuse anything but one small still PNG picture.

    Every part's checksum is checked, only the parts a still picture needs are allowed, the size is read from its
    header, and nothing may follow its end.

    Args:
        name: The picture's name, for messages.
        data: Its bytes.
        limits: What the panel accepts.

    Raises:
        EffectRefused: When it is not acceptable.
    """
    if len(data) > limits.image_kb * 1024:
        raise EffectRefused(f"{name} is larger than {limits.image_kb} KB.")
    if not data.startswith(_PNG):
        raise EffectRefused(f"{name} is not a PNG picture.")
    at = len(_PNG)
    seen: list[bytes] = []
    while at < len(data):
        if at + 12 > len(data):
            raise EffectRefused(f"{name} is cut short.")
        (length,) = struct.unpack(">I", data[at : at + 4])
        kind, end = data[at + 4 : at + 8], at + 12 + length
        if end > len(data):
            raise EffectRefused(f"{name} is cut short.")
        if kind not in _PNG_PARTS:
            raise EffectRefused(f"{name} has a part a still picture does not need; save it again as a plain PNG.")
        if struct.unpack(">I", data[end - 4 : end])[0] != zlib.crc32(data[at + 4 : end - 4]):
            raise EffectRefused(f"{name} is damaged.")
        if (kind == b"IHDR") != (not seen):
            raise EffectRefused(f"{name} is not a PNG picture.")
        if kind == b"IHDR":
            if length != 13:
                raise EffectRefused(f"{name} is not a PNG picture.")
            width, height = struct.unpack(">II", data[at + 8 : at + 16])
            if not 1 <= width <= limits.image_px or not 1 <= height <= limits.image_px:
                raise EffectRefused(f"{name} is {width} x {height} pixels; at most {limits.image_px} each way.")
        seen.append(kind)
        at = end
        if kind == b"IEND":
            break
    if at != len(data) or not seen or seen[-1] != b"IEND" or b"IDAT" not in seen:
        raise EffectRefused(f"{name} is not one complete PNG picture.")
