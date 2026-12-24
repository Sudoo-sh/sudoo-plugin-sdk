"""Tests of visual effects: the format's checks, and that the package holds data only."""

from __future__ import annotations

import copy
import json
import struct
import zlib
from pathlib import Path
from typing import Any

import pytest

from sudoo_plugin_sdk.effect import EffectRefused, Limits, check_effect, check_png, parse_effect
from sudoo_plugin_sdk.manifest import load_manifest
from sudoo_plugin_sdk.package import collect
from sudoo_plugin_sdk.validate import validate
from tests.conftest import ProjectFactory

EXAMPLE: dict[str, Any] = {
    "format": 1,
    "name": {"en": "Rain", "ar": "مطر"},
    "dates": {"from": "11-01", "to": "03-01"},
    "particles": [
        {
            "shape": "streak",
            "size": [8, 20],
            "speed": [400, 900],
            "density": 60,
            "colours": {"light": ["#90a0b0"], "dark": ["#c0d0e0"]},
        }
    ],
}


def _png(width: int = 8, height: int = 8, extra: bytes = b"") -> bytes:
    """Make a small PNG picture.

    Args:
        width: Its width.
        height: Its height.
        extra: Bytes put after its end.

    Returns:
        The file's bytes.
    """

    def part(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    rows = zlib.compress((b"\0" + b"\0" * 4 * width) * height)
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", header) + part(b"IDAT", rows) + part(b"IEND", b"") + extra


def test_a_description_is_read() -> None:
    """Test: a good description comes back as it was."""
    assert parse_effect(json.dumps(EXAMPLE).encode()) == EXAMPLE


@pytest.mark.parametrize(
    ("path", "value", "says"),
    [
        (("script",), "x", "unknown fields: script"),
        (("format",), 2, "not a format"),
        (("particles", 0, "density"), 161, "Too many particles"),
        (("particles", 0, "speed"), [900, 400], "lower number"),
        (("particles", 0, "size"), [1, 4000], "from 0.5 to 48"),
        (("particles", 0, "shape"), "confetti", "one of"),
        (("particles", 0, "colours", "light"), ["url(x)"], "colour"),
        (("dates", "to"), "02-31", "MM-DD"),
    ],
)
def test_what_is_refused(path: tuple[Any, ...], value: Any, says: str) -> None:
    """Test: unknown fields, numbers out of range and wrong values are refused with the reason."""
    effect: Any = copy.deepcopy(EXAMPLE)
    at = effect
    for step in path[:-1]:
        at = at[step]
    at[path[-1]] = value
    with pytest.raises(EffectRefused, match=says):
        check_effect(effect)


SNOW: dict[str, Any] = {
    **EXAMPLE,
    "settle": {
        "on": True,
        "height": 5,
        "deep": {"height": 24, "minutes": 25},
        "colours": {"light": ["#ffffff"], "dark": ["#fafdff"]},
    },
    "play": {"brush": True, "balls": True, "snowman": True},
}


def test_snow_that_gets_deeper_and_can_be_played_with() -> None:
    """Test: deep and play are accepted, each may be left out, and play that allows nothing needs nothing."""
    assert check_effect(SNOW) == SNOW
    assert check_effect({**SNOW, "play": {"brush": True}})
    assert check_effect({name: value for name, value in SNOW.items() if name != "play"})
    assert check_effect({**EXAMPLE, "play": {"brush": False}})


@pytest.mark.parametrize(
    ("changes", "play", "says"),
    [
        ({"deep": {"height": 24}}, {}, "effect.settle.deep lacks minutes"),
        ({"deep": {"height": 41, "minutes": 25}}, {}, "from 4 to 40"),
        ({"deep": {"height": 24, "minutes": 0}}, {}, "from 1 to 240"),
        ({"deep": {"height": 24, "minutes": 241}}, {}, "from 1 to 240"),
        ({"deep": {"height": 24, "minutes": 25, "speed": 2}}, {}, "unknown fields: speed"),
        ({"deep": {"height": 4, "minutes": 25}}, {}, "must not be lower than effect.settle.height"),
        ({"look": "pieces"}, {}, 'goes with the look "layer"'),
        ({"on": False}, {"brush": True}, "effect.play needs effect.settle.deep"),
        ({}, {"brush": 1}, "true or false"),
        ({}, {"fight": True}, "unknown fields: fight"),
        ({}, {"snowman": True}, "effect.play.snowman needs effect.play.balls"),
    ],
)
def test_what_deep_and_play_may_not_say(changes: dict[str, Any], play: dict[str, Any], says: str) -> None:
    """Test: the same limits as the panel's, with the reason."""
    with pytest.raises(EffectRefused, match=says):
        check_effect({**SNOW, "settle": {**SNOW["settle"], **changes}, "play": play})


def test_repeated_fields_and_odd_numbers_are_refused() -> None:
    """Test: a field named twice, NaN and text that is not JSON are refused."""
    for text in ('{"format": 1, "format": 1}', '{"format": NaN}', "{"):
        with pytest.raises(EffectRefused):
            parse_effect(text.encode())


def test_pictures() -> None:
    """Test: only one small still PNG is accepted."""
    check_png("a.png", _png())
    with pytest.raises(EffectRefused, match="257 x 8"):
        check_png("a.png", _png(257))
    with pytest.raises(EffectRefused, match="complete"):
        check_png("a.png", _png(extra=b"<script>"))
    with pytest.raises(EffectRefused, match="not a PNG"):
        check_png("a.png", b"<svg/>")
    with pytest.raises(EffectRefused, match="larger"):
        check_png("a.png", _png() * 40, Limits(image_kb=1))


def test_the_starter_packs_data_only(make_project: ProjectFactory) -> None:
    """Test: a new effect validates without warnings, and its package has no code."""
    project = make_project("effect")
    report = validate(project)
    assert (report.errors, report.warnings) == ([], [])
    names = set(collect(project, load_manifest(project)).files)
    assert names == {"manifest.json", "assets/effect.json", "README.md", "CHANGELOG.md", "LICENSE.md"}


@pytest.mark.parametrize("field", ["permissions", "settings", "outbound", "requires", "entry_points"])
def test_the_manifest_declares_nothing_that_runs(make_project: ProjectFactory, field: str) -> None:
    """Test: entry points, permissions, settings and requirements are refused for an effect."""
    given: dict[str, Any] = {
        "permissions": ["docker"],
        "settings": [{"key": "a", "type": "string", "label": "A"}],
        "requires": ["com.example.other"],
        "outbound": [{"name": "a", "host": "api.example.com", "paths": ["/v1"], "purpose": "Test"}],
        "entry_points": {"sudoo.themes": {"a": "b:C"}},
    }
    errors = validate(make_project("effect", **{field: given[field]})).errors
    assert any(f"remove {field}" in error for error in errors)


def test_other_files_are_refused(make_project: ProjectFactory) -> None:
    """Test: code, and files the description does not name, are refused; a named picture must be there."""
    project = make_project("effect")
    (project / "assets" / "extra.js").write_text("1")
    (project / "src").mkdir()
    errors = validate(project).errors
    assert any("assets/extra.js is not used" in error for error in errors)
    assert any("remove src/" in error for error in errors)
    description = project / "assets" / "effect.json"
    effect = json.loads(description.read_text())
    effect["particles"][0].pop("colours")
    effect["particles"][0] |= {"shape": "image", "image": "drop.png"}
    description.write_text(json.dumps(effect))
    assert any("drop.png is named" in error for error in validate(project).errors)
    Path(project / "assets" / "drop.png").write_bytes(_png())
    assert not any("drop.png" in error for error in validate(project).errors)


@pytest.mark.parametrize("name", ["README.ar.md", "NOTICE.html", "assets/notes.md"])
def test_texts_the_hub_and_the_panel_refuse(make_project: ProjectFactory, name: str) -> None:
    """Test: a text outside the hub's and the panel's list is refused, also as the longer description."""
    project = make_project("effect", long_description_file=name)
    (project / name).write_text("About")
    assert any(f"{name} is not used" in error for error in validate(project).errors)


def test_an_icon_is_a_picture(make_project: ProjectFactory) -> None:
    """Test: an icon may be in the package, a file of another kind named as the icon may not."""
    project = make_project("effect", icon="assets/icon.svg")
    (project / "assets" / "icon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 8'/>")
    assert validate(project).errors == []
    project = make_project("effect", icon="run.py")
    (project / "run.py").write_text("1")
    assert any("run.py is not used" in error for error in validate(project).errors)


def test_every_other_type_still_needs_an_entry_point(make_project: ProjectFactory) -> None:
    """Test: leaving the entry points out is only for effects."""
    errors = validate(make_project("theme", entry_points={})).errors
    assert any("at least one group" in error for error in errors)
