"""The failure-helper interface, the manifest fields that go with it, and the fake run."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from sudoo_plugin_sdk import ServiceError
from sudoo_plugin_sdk.manifest import Manifest
from sudoo_plugin_sdk.plugins import (
    BranchFiles,
    FailureAnswer,
    FailureEvidence,
    FailureHelper,
    FailureRun,
    HttpRequest,
    HttpResponse,
    RunLimits,
    RunStopped,
    Transport,
)
from sudoo_plugin_sdk.testing import FakeRun

OUTBOUND: dict[str, Any] = {
    "name": "model",
    "host": "api.example.com",
    "paths": ["/v1/messages"],
    "secret": "api_key",
    "header": "x-api-key",
    "purpose": "Sends the failure to the model",
}


def _manifest(**changes: Any) -> dict[str, Any]:
    """Make a manifest of a failure helper.

    Args:
        **changes: Fields to replace.

    Returns:
        The manifest.
    """
    return {
        "id": "com.example.helper",
        "name": "Helper",
        "version": "1.0.0",
        "sdk_version": ">=0.1.0,<1.0.0",
        "min_sudoo_version": "3.0.0",
        "author": {"name": "Example"},
        "description": "Explains failures for tests.",
        "license": "MIT",
        "type": "failure_helper",
        "entry_points": {"sudoo.failure_helpers": {"helper": "helper.plugin:Helper"}},
        "settings": [{"key": "api_key", "type": "secret", "label": "Key", "label_ar": "المفتاح", "required": True}],
        "permissions": ["instances.read", "code.read", "network.outbound"],
        "outbound": [OUTBOUND],
        **changes,
    }


def test_a_failure_helper_manifest() -> None:
    """Test: the new type, permission, setting fields and outbound destination are accepted."""
    manifest = Manifest.model_validate(_manifest())
    assert manifest.outbound[0].port == 443
    assert manifest.settings[0].required


@pytest.mark.parametrize(
    "change",
    [
        {"host": "*.example.com"},
        {"host": "10.0.0.1"},
        {"host": "localhost"},
        {"host": "panel.internal"},
        {"host": "API.example.com"},
        {"host": "user@example.com"},
        {"host": "example.com:8443"},
        {"paths": []},
        {"paths": ["/v1/../admin"]},
        {"paths": ["/v1?key=x"]},
        {"paths": ["//other.example.com/x"]},
        {"secret": "model"},
        {"header": "host"},
        {"prefix": "a\r\nx: y"},
        {"scheme": "http"},
    ],
)
def test_a_destination_must_be_exact_and_public(change: dict[str, Any]) -> None:
    """Test: wildcards, addresses, private names, loose paths and unknown fields are refused."""
    with pytest.raises(ValidationError):
        Manifest.model_validate(_manifest(outbound=[{**OUTBOUND, **change}]))


def test_outbound_needs_its_permission_and_unique_names() -> None:
    """Test: outbound without network.outbound, or with a repeated name, is refused."""
    with pytest.raises(ValidationError, match=r"network\.outbound"):
        Manifest.model_validate(_manifest(permissions=["instances.read"]))
    with pytest.raises(ValidationError, match="unique"):
        Manifest.model_validate(_manifest(outbound=[OUTBOUND, OUTBOUND]))


@pytest.mark.parametrize(
    "setting",
    [
        {"type": "string", "minimum": 1},
        {"type": "integer", "minimum": 5, "maximum": 1},
        {"type": "integer", "minimum": 5, "default": 1},
        {"type": "integer", "max_length": 5},
        {"type": "string", "max_length": 2, "default": "long"},
        {"type": "string", "max_length": 5000},
    ],
)
def test_setting_limits_fit_the_type(setting: dict[str, Any]) -> None:
    """Test: limits of the wrong type, the wrong way round or broken by the default are refused."""
    with pytest.raises(ValidationError):
        Manifest.model_validate(_manifest(outbound=[], settings=[{"key": "x", "label": "X", **setting}]))


class Helper:
    """A small failure helper."""

    name = "helper"
    label = "Helper"

    def explain(self, failure: FailureEvidence, run: FailureRun) -> FailureAnswer:
        """Answer with the first line of the first match."""
        run.progress("reading")
        found = run.files.search("boom")
        response = run.transport("model")(HttpRequest("POST", "/v1/messages", {}, b"{}"))
        return FailureAnswer("found", summary=f"{found[0].path}:{found[0].line} {response.status}")


def test_the_fake_run_stands_in_for_the_panel() -> None:
    """Test: a helper runs against FakeRun, which satisfies the protocols."""
    run = FakeRun({"sale/models.py": "one\nraise Boom()\n"}, lambda _name, _request: HttpResponse(200))
    assert isinstance(run, FailureRun)
    assert isinstance(run.files, BranchFiles)
    assert isinstance(run.transport("model"), Transport)
    assert isinstance(Helper(), FailureHelper)
    answer = Helper().explain(FailureEvidence("build", "Shop", "main", "staging"), run)
    assert answer.summary == "sale/models.py:2 200"
    assert run.steps == ["reading"]
    assert run.used().requests == 1
    assert run.files.read("sale/models.py", 2, 1).lines == ("raise Boom()",)
    assert [e.kind for e in run.files.list()] == ["folder"]
    with pytest.raises(ServiceError):
        run.files.read("nope.py")


def test_the_fake_run_stops_at_its_limits() -> None:
    """Test: requests and file calls over the limit, and a stop, raise RunStopped."""
    run = FakeRun({}, lambda _n, _r: HttpResponse(200), limits=RunLimits(1, 1, 0, 0))
    with pytest.raises(RunStopped) as stopped:
        run.transport("model")(HttpRequest("POST", "/v1/messages"))
    assert stopped.value.reason == "requests"
    with pytest.raises(RunStopped):
        run.files.list()
    run.stop = "budget"
    with pytest.raises(RunStopped, match="budget"):
        run.check()
