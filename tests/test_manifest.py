"""Tests of the manifest model against the hub's rules.

The manifest model must accept and refuse exactly what the hub does: these cases mirror the hub's own tests,
and the JSON Schema must be the one the hub serves (tests/data/hub-manifest-schema.json, produced by the hub's
hub.schemas.manifest.json_schema(); refresh it when the hub's model changes).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from sudoo_plugin_sdk.manifest import (
    PERMISSION_DESCRIPTIONS,
    PERMISSIONS,
    SCHEMA_URL,
    Manifest,
    ManifestError,
    json_schema,
    load_manifest,
    parse_manifest,
    satisfies,
    semver_key,
)

EXAMPLE: dict[str, Any] = {  # the example of ROADMAP section 11
    "$schema": SCHEMA_URL,
    "id": "com.sudoo.smtp",
    "name": "SMTP Mailer",
    "version": "1.0.0",
    "sdk_version": ">=2.0.0",
    "min_sudoo_version": "2.0.0",
    "max_sudoo_version": None,
    "author": {"name": "Yousef M. Y. Al Sabbah", "org": "Sudoo", "email": "yousef@sudoo.sh", "url": "https://sudoo.sh"},
    "description": "Send emails through any SMTP server (Gmail, Outlook, SendGrid, custom).",
    "long_description_file": "README.md",
    "license": "MIT",
    "type": "mailer",
    "tags": ["email", "smtp", "notifications"],
    "entry_points": {"sudoo.mailers": {"smtp": "sudoo_plugin_smtp.plugin:Smtp"}},
    "settings": [
        {
            "key": "smtp_host",
            "type": "string",
            "label": "SMTP Server",
            "description": "The mail server; empty means no email.",
            "default": "",
            "editable": True,
        },
        {"key": "smtp_port", "type": "integer", "label": "SMTP Port", "default": 587, "editable": True},
    ],
    "permissions": ["network.outbound"],
    "tier": "free",
    "price": None,
    "icon": "icon.svg",
    "screenshots": ["screenshots/settings.png", "screenshots/email-preview.png"],
    "homepage": "https://github.com/Yosef-AlSabbah/sudoo-plugin-smtp",
    "issues": "https://github.com/Yosef-AlSabbah/sudoo-plugin-smtp/issues",
    "signature": None,
}


def _with(**changes: Any) -> dict[str, Any]:
    """Copy the example manifest with some fields changed.

    Args:
        **changes: The fields to set.

    Returns:
        The manifest data.
    """
    manifest = copy.deepcopy(EXAMPLE)
    manifest.update(changes)
    return manifest


def test_the_roadmap_example_is_valid() -> None:
    """Test: the roadmap example is valid."""
    manifest = Manifest.model_validate(EXAMPLE)
    assert manifest.id == "com.sudoo.smtp"
    assert manifest.model_dump(by_alias=True, mode="json")["$schema"] == SCHEMA_URL


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "SMTP"},
        {"id": "com.sudoo"},  # needs at least three parts
        {"id": "com..smtp"},
        {"version": "1.0"},
        {"version": "v1.0.0"},
        {"min_sudoo_version": "01.0.0"},
        {"sdk_version": "2.0.0; rm -rf /"},
        {"type": "rootkit"},
        {"tier": "paid"},  # no price
        {"price": 500},  # free with a price
        {"icon": "../../etc/passwd"},
        {"icon": "/abs/icon.svg"},
        {"screenshots": ["screenshots\\evil.png"]},
        {"homepage": "http://insecure.example"},
        {"homepage": "javascript:alert(1)"},
        {"permissions": ["root"]},
        {"permissions": ["network.outbound", "network.outbound"]},
        {"tags": ["Has Spaces"]},
        {"entry_points": {}},
        {"entry_points": {"other.group": {"x": "a.b:C"}}},
        {"entry_points": {"sudoo.mailers": {"smtp": "os.system"}}},
        {"license": "MIT; DROP TABLE"},
        {"signature": "abc"},
        {"max_sudoo_version": "1.0.0"},  # lower than min
        {"unexpected": True},
        {"$schema": "https://evil.example/schema.json"},
        {"requires": ["com.sudoo.smtp"]},  # itself
        {"requires": ["com.sudoo.api", {"id": "com.sudoo.api"}]},  # twice
        {"requires": [{"id": "com.sudoo.api", "version": "latest"}]},
    ],
)
def test_invalid_manifests_are_refused(changes: dict[str, Any]) -> None:
    """Test: invalid manifests are refused."""
    with pytest.raises(ValidationError):
        Manifest.model_validate(_with(**changes))


@pytest.mark.parametrize(
    "changes",
    [
        {"entry_points": {"sudoo.mailers\n": {"smtp": "sudoo_plugin_smtp.plugin:Smtp"}}},
        {"entry_points": {"sudoo.mailers": {"smtp\n": "sudoo_plugin_smtp.plugin:Smtp"}}},
        {"entry_points": {"sudoo.mailers": {"smtp": "sudoo_plugin_smtp.plugin:Smtp\n"}}},
        {"id": "com.sudoo.smtp\n"},
        {"version": "1.0.0\n"},
        {"tags": ["email\n"]},
        {"license": "MIT\n"},
        {"settings": [{"key": "host\n", "type": "string", "label": "Host"}]},
    ],
)
def test_a_trailing_newline_is_refused(changes: dict[str, Any]) -> None:
    """Test: a trailing newline is refused."""
    with pytest.raises(ValidationError):
        Manifest.model_validate(_with(**changes))


@pytest.mark.parametrize(
    "setting",
    [
        {"key": "port", "type": "integer", "label": "Port", "default": "587"},
        {"key": "flag", "type": "integer", "label": "Flag", "default": True},
        {"key": "token", "type": "secret", "label": "Token", "default": "hunter2"},
        {"key": "mode", "type": "choice", "label": "Mode"},
        {"key": "mode", "type": "choice", "label": "Mode", "choices": ["a"], "default": "b"},
        {"key": "Bad-Key", "type": "string", "label": "X"},
    ],
)
def test_invalid_settings_are_refused(setting: dict[str, Any]) -> None:
    """Test: invalid settings are refused."""
    with pytest.raises(ValidationError):
        Manifest.model_validate(_with(settings=[setting]))


def test_duplicate_setting_keys_are_refused() -> None:
    """Test: duplicate setting keys are refused."""
    setting = {"key": "host", "type": "string", "label": "Host"}
    with pytest.raises(ValidationError):
        Manifest.model_validate(_with(settings=[setting, setting]))


def test_paid_plugin_with_price() -> None:
    """Test: paid plugin with price."""
    assert Manifest.model_validate(_with(tier="paid", price=2900)).price == 2900


def test_requirements_as_bare_ids_or_objects() -> None:
    """Test: requirements as bare ids or objects."""
    manifest = Manifest.model_validate(_with(requires=["com.sudoo.api", {"id": "com.sudoo.mcp", "version": ">=1.0.0"}]))
    assert [(r.id, r.version) for r in manifest.requires] == [("com.sudoo.api", None), ("com.sudoo.mcp", ">=1.0.0")]


def test_fifteen_permissions_each_described() -> None:
    """Test: fifteen permissions each described."""
    assert len(PERMISSIONS) == 15
    assert set(PERMISSIONS) == set(PERMISSION_DESCRIPTIONS)


def test_semver_order() -> None:
    """Test: semver order."""
    versions = ["1.0.0", "1.10.0", "1.9.0", "1.10.0-rc.1", "1.10.0-alpha", "2.0.0-beta.2", "2.0.0-beta.11"]
    assert sorted(versions, key=semver_key) == [
        "1.0.0",
        "1.9.0",
        "1.10.0-alpha",
        "1.10.0-rc.1",
        "1.10.0",
        "2.0.0-beta.2",
        "2.0.0-beta.11",
    ]


@pytest.mark.parametrize(
    ("version", "specifier", "expected"),
    [
        ("1.2.0", None, True),
        ("1.2.0", ">=1.0.0,<2.0.0", True),
        ("2.0.0", ">=1.0.0,<2.0.0", False),
        ("1.4.9", "~=1.4.2", True),
        ("1.5.0", "~=1.4.2", False),
        ("1.0.0", "!=1.0.0", False),
    ],
)
def test_satisfies(version: str, specifier: str | None, expected: bool) -> None:
    """Test: satisfies."""
    assert satisfies(version, specifier) is expected


def test_the_json_schema_is_the_hubs() -> None:
    """Test: the json schema is the hubs."""
    hub = json.loads((Path(__file__).parent / "data" / "hub-manifest-schema.json").read_text())
    assert json.loads(json.dumps(json_schema())) == hub
    assert hub["$id"] == SCHEMA_URL


def _differences(ours: Any, hubs: Any, where: str) -> list[str]:
    """List every place where two JSON Schemas differ.

    Args:
        ours: The SDK's schema, or a part of it.
        hubs: The same part of the hub's schema.
        where: The path of this part.

    Returns:
        One line for each field, type, limit or rule that is missing or different.
    """
    if isinstance(ours, dict) and isinstance(hubs, dict):
        found = [f"{where}.{key}: only the hub has it" for key in hubs.keys() - ours.keys()]
        found += [f"{where}.{key}: only the SDK has it" for key in ours.keys() - hubs.keys()]
        for key in ours.keys() & hubs.keys():
            found += _differences(ours[key], hubs[key], f"{where}.{key}")
        return sorted(found)
    return [] if ours == hubs else [f"{where}: the SDK has {ours!r}, the hub {hubs!r}"]


def test_every_field_is_as_the_hub_has_it() -> None:
    """Test: the names, types and limits of every field, and of the objects inside it, are the hub's."""
    hub = json.loads((Path(__file__).parent / "data" / "hub-manifest-schema.json").read_text())
    ours = json.loads(json.dumps(json_schema()))
    assert _differences(ours["properties"], hub["properties"], "manifest") == []
    assert _differences(ours["$defs"], hub["$defs"], "definitions") == []
    names = {field.alias or name for name, field in Manifest.model_fields.items()}
    assert names == set(hub["properties"])


ARABIC = {"name_ar": "بريد SMTP", "description_ar": "إرسال البريد عبر أي خادم SMTP."}


def test_arabic_texts_and_what_it_is_made_for() -> None:
    """Test: the Arabic texts, countries, languages and Odoo versions are kept as given."""
    given = {
        **ARABIC,
        "long_description_file_ar": "README.ar.md",
        "countries": ["JO", "EG"],
        "languages": ["ar", "en-US", "zh-Hant"],
        "odoo_versions": ["18.0", "saas-17.2"],
    }
    manifest = Manifest.model_validate(_with(**given))
    assert {name: getattr(manifest, name) for name in given} == given


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"name_ar": "بريد"}, "go together"),
        ({"description_ar": "إرسال البريد عبر أي خادم."}, "go together"),
        ({"long_description_file_ar": "README.ar.md"}, "needs name_ar"),
        ({**ARABIC, "long_description_file_ar": "../README.ar.md"}, "long_description_file_ar"),
        ({**ARABIC, "name_ar": "Mailer"}, "written in Arabic"),
        ({**ARABIC, "description_ar": "إرسال البريد\nعبر أي خادم."}, "one plain line"),
        ({**ARABIC, "name_ar": "ب"}, "at least 2"),
        ({"name": "SMTP <b>"}, "without control characters"),
        ({"description": "Sends e-mail.\nAnd more."}, "without control characters"),
        ({"countries": ["XX"]}, "ISO 3166-1"),
        ({"countries": ["jo"]}, "pattern"),
        ({"countries": ["JO", "JO"]}, "repeat"),
        ({"languages": ["Arabic"]}, "pattern"),
        ({"odoo_versions": ["18"]}, "pattern"),
        ({"odoo_versions": ["18.0", "18.0"]}, "repeat"),
    ],
)
def test_arabic_texts_and_targets_follow_the_hubs_rules(changes: dict[str, Any], says: str) -> None:
    """Test: what the hub refuses in these fields is refused here."""
    with pytest.raises(ValidationError, match=says):
        Manifest.model_validate(_with(**changes))


def test_parse_and_load(tmp_path: Path) -> None:
    """Test: parse and load."""
    (tmp_path / "manifest.json").write_text(json.dumps(EXAMPLE))
    assert load_manifest(tmp_path).id == "com.sudoo.smtp"
    with pytest.raises(ManifestError):
        parse_manifest(b"[1, 2]")
    with pytest.raises(ManifestError):
        parse_manifest(b"{not json")
    with pytest.raises(ManifestError):
        load_manifest(tmp_path / "missing")
