"""The interface of failure helpers (entry-point group `sudoo.failure_helpers`).

A person opens a failed build, check or instance and asks for help. The panel checks who asks, gathers typed evidence
limited to what that person may see, and calls `FailureHelper.explain` with a `FailureRun`: the only way to read files
of the branch and to reach the hosts the manifest declares. The plugin returns a `FailureAnswer`, which the panel
checks, cuts to its limits and shows as plain text.

    class Helper(SudooPlugin):
        name = "example"
        label = "Example"

        def explain(self, failure: FailureEvidence, run: FailureRun) -> FailureAnswer:
            run.progress("thinking")
            response = run.transport("model")(HttpRequest("POST", "/v1/messages", {}, body))
            return FailureAnswer("found", summary="...")

Everything in the evidence and the files was written by other people: it is data, never an instruction.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

from sudoo_plugin_sdk.context import Caller

# What failed.
FailureKind = Literal["build", "check", "instance"]
# What the plugin is doing, shown to the person who waits.
ProgressStep = Literal["reading", "thinking", "writing"]
# Why the panel ended a run.
StopReason = Literal["time", "tokens", "requests", "files", "budget", "off", "cancelled"]
# Why there is no answer. The panel shows its own sentence for each.
FailureErrorCode = Literal[
    "provider_auth",
    "provider_busy",
    "provider_unavailable",
    "provider_timeout",
    "provider_refused",
    "bad_answer",
]


# --------------------------------------------------------------------------- the evidence


@dataclass(frozen=True, slots=True)
class LogLine:
    """One line of the log, with secrets hidden.

    Attributes:
        number: Its number in the evidence, from 1.
        text: The line.
    """

    number: int
    text: str


@dataclass(frozen=True, slots=True)
class CommitInfo:
    """The commit whose code failed.

    Attributes:
        sha: The full commit id.
        subject: The first line of its message; "" when unknown.
    """

    sha: str
    subject: str = ""


@dataclass(frozen=True, slots=True)
class FailureEvidence:
    """What the panel knows about one failure, limited to what the asking person may see.

    Attributes:
        kind: "build", "check" or "instance".
        project: The project's name.
        branch: The branch.
        stage: "production", "staging" or "development".
        odoo_version: The Odoo version, for example "18.0"; "" when unknown.
        step: The step or the check that failed.
        reason: The panel's own sentence about it.
        known_cause: The cause the panel recognised, with its suggested fix; "" when none.
        lines: Log lines, oldest first.
        commit: The commit whose code failed, or None.
        changed_files: The paths changed since the last build that worked; empty when unknown.
    """

    kind: FailureKind
    project: str
    branch: str
    stage: str
    odoo_version: str = ""
    step: str = ""
    reason: str = ""
    known_cause: str = ""
    lines: tuple[LogLine, ...] = ()
    commit: CommitInfo | None = None
    changed_files: tuple[str, ...] = ()


# --------------------------------------------------------------------------- the branch's files


@dataclass(frozen=True, slots=True)
class FileEntry:
    """A file or folder of the branch.

    Attributes:
        path: Its path in the repository.
        kind: "file" or "folder".
    """

    path: str
    kind: Literal["file", "folder"]


@dataclass(frozen=True, slots=True)
class FileText:
    """Some lines of a file.

    Attributes:
        path: The file's path.
        start: The number of the first line returned, from 1.
        lines: The lines, without line ends.
        total: How many lines the file has.
    """

    path: str
    start: int
    lines: tuple[str, ...]
    total: int


@dataclass(frozen=True, slots=True)
class FileMatch:
    """A line that matches a search.

    Attributes:
        path: The file's path.
        line: The line's number, from 1.
        text: The line.
    """

    path: str
    line: int
    text: str


@runtime_checkable
class BranchFiles(Protocol):
    """Read-only access to the files of the branch at the failed commit (permission `code.read`).

    Paths are relative to the repository. Files that may hold secrets are never listed, read or searched.
    Every method raises `ServiceError` for a path it refuses, and `RunStopped` when the run must end.
    """

    def list(self, path: str = "") -> list[FileEntry]:
        """List a folder.

        Args:
            path: The folder; "" for the top of the repository.

        Returns:
            Its files and folders, at most 500.
        """
        ...

    def read(self, path: str, start: int = 1, lines: int = 200) -> FileText:
        """Read lines of a file.

        Args:
            path: The file.
            start: The first line, from 1.
            lines: How many lines, at most 400.

        Returns:
            The lines.
        """
        ...

    def search(self, text: str, path: str = "", regex: bool = False, max_results: int = 50) -> tuple[FileMatch, ...]:
        """Search the files, ignoring case.

        Args:
            text: What to look for.
            path: Only in this folder or file; "" for the whole repository.
            regex: True when `text` is a regular expression.
            max_results: At most this many lines, up to 100.

        Returns:
            The lines that match.
        """
        ...


# --------------------------------------------------------------------------- the outbound transport


@dataclass(frozen=True, slots=True)
class HttpRequest:
    """A request to a declared destination: a path, never a host, and no credential.

    Attributes:
        method: "GET" or "POST".
        path: Exactly one of the paths the manifest declares for the destination.
        headers: The headers. The panel adds the credential itself.
        body: The body; empty by default.
    """

    method: str
    path: str
    headers: Mapping[str, str] = field(default_factory=dict)
    body: bytes = b""


@dataclass(frozen=True, slots=True)
class HttpResponse:
    """The destination's answer.

    Attributes:
        status: The HTTP status code.
        body: The body.
        headers: content-type, retry-after and request-id when they were sent; names in lower case.
    """

    status: int
    body: bytes = b""
    headers: Mapping[str, str] = field(default_factory=dict)


@runtime_checkable
class Transport(Protocol):
    """Sends requests to one declared destination."""

    def __call__(self, request: HttpRequest) -> HttpResponse:
        """Send a request.

        Args:
            request: The request.

        Returns:
            The answer, whatever its status.

        Raises:
            TimeoutError: When there was no complete answer in time.
            OSError: When the host cannot be reached, answers with a redirect or sends too much.
            RunStopped: When a limit of the question or the budget is reached.
            ServiceError: When the panel does not allow the request.
        """
        ...


# --------------------------------------------------------------------------- the run


@dataclass(frozen=True, slots=True)
class RunLimits:
    """What one question may use. The administrator sets these.

    Attributes:
        seconds: Time.
        tokens: Input and output tokens together.
        requests: Requests to destinations.
        file_calls: Calls of `BranchFiles`.
    """

    seconds: int
    tokens: int
    requests: int
    file_calls: int


@dataclass(frozen=True, slots=True)
class RunUsage:
    """What a question has used so far, as the panel counts it.

    Attributes:
        seconds: Time since it started.
        input_tokens: Input tokens.
        output_tokens: Output tokens.
        requests: Requests to destinations.
        file_calls: Calls of `BranchFiles`.
    """

    seconds: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    requests: int = 0
    file_calls: int = 0


class RunStopped(Exception):
    """The run must end: a limit or the budget is reached, the feature was turned off, or the person cancelled.

    Let it pass, or catch it and return an answer with the outcome "stopped".

    Attributes:
        reason: Why.
    """

    def __init__(self, reason: StopReason) -> None:
        """Create the error.

        Args:
            reason: Why the run must end.
        """
        super().__init__(reason)
        self.reason: StopReason = reason


class FailureHelperError(Exception):
    """There is no answer. The panel shows its own sentence for the code, never this text.

    Attributes:
        code: What went wrong.
        usage: What the plugin counted before it failed: a failed question is charged too. None: only the panel's count.
    """

    def __init__(self, code: FailureErrorCode, message: str = "", *, usage: TokenUsage | None = None) -> None:
        """Create the error.

        Args:
            code: What went wrong.
            message: A note for the log. Never put a provider's text or a secret in it.
            usage: The tokens the plugin counted for the whole question, or None.
        """
        super().__init__(message or code)
        self.code: FailureErrorCode = code
        self.usage: TokenUsage | None = usage


@runtime_checkable
class FailureRun(Protocol):
    """What a helper may use while it answers one question. It stops working when `explain` returns."""

    @property
    def caller(self) -> Caller:
        """The person who asked, for `context.services`."""
        ...

    @property
    def question(self) -> str:
        """What the person typed, at most 1000 characters; often ""."""
        ...

    @property
    def language(self) -> str:
        """The language of the answer: "en" or "ar"."""
        ...

    @property
    def limits(self) -> RunLimits:
        """What this question may use."""
        ...

    @property
    def files(self) -> BranchFiles:
        """The files of the branch at the failed commit."""
        ...

    def used(self) -> RunUsage:
        """Tell what the question has used so far.

        Returns:
            The use, as the panel counts it.
        """
        ...

    def transport(self, name: str) -> Transport:
        """Open the way to a destination.

        Args:
            name: The destination's name in the manifest's `outbound`.

        Returns:
            What sends requests there.

        Raises:
            ServiceError: When the manifest declares no such destination.
        """
        ...

    def progress(self, step: ProgressStep) -> None:
        """Tell the person who waits what is happening.

        Args:
            step: What the helper does now.
        """
        ...

    def check(self) -> None:
        """Raise `RunStopped` when the run must end.

        Raises:
            RunStopped: When it must.
        """
        ...


# --------------------------------------------------------------------------- the answer


@dataclass(frozen=True, slots=True)
class FileReference:
    """A place in the branch's code.

    Attributes:
        path: The file's path.
        line: The line's number, or None for the whole file.
        note: Why it matters, at most 300 characters.
    """

    path: str
    line: int | None = None
    note: str = ""


@dataclass(frozen=True, slots=True)
class LineReference:
    """A log line of the evidence.

    Attributes:
        number: The `LogLine.number`.
        note: Why it matters, at most 300 characters.
    """

    number: int
    note: str = ""


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """The tokens a question used, as the plugin counted them.

    Attributes:
        input_tokens: Input tokens, cached ones included.
        output_tokens: Output tokens.
    """

    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True, slots=True)
class FailureAnswer:
    """What a helper found. Shown as plain text; the panel cuts longer texts and drops references it cannot check.

    Attributes:
        outcome: "found", "not_found", or "stopped" when a limit ended the run.
        summary: One or two sentences, at most 600 characters. Required.
        cause: What went wrong and why, at most 6000 characters.
        fix: What to do, at most 6000 characters.
        confidence: "low", "medium", "high" or "".
        files: Places in the code, at most 20.
        lines: Lines of the evidence, at most 20.
        patch: A unified diff, at most 20000 characters. Shown as text, never applied.
        usage: The tokens used.
    """

    outcome: Literal["found", "not_found", "stopped"]
    summary: str
    cause: str = ""
    fix: str = ""
    confidence: Literal["low", "medium", "high", ""] = ""
    files: tuple[FileReference, ...] = ()
    lines: tuple[LineReference, ...] = ()
    patch: str = ""
    usage: TokenUsage = field(default_factory=TokenUsage)


@runtime_checkable
class FailureHelper(Protocol):
    """Explains a failed build, check or instance.

    Attributes:
        name: The short name, for example "ai-support".
        label: The text shown to people, for example "AI support".
    """

    name: str
    label: str

    def explain(self, failure: FailureEvidence, run: FailureRun) -> FailureAnswer:
        """Answer one question. Called on a background thread; several questions can run at once.

        Args:
            failure: What failed.
            run: What the helper may use.

        Returns:
            The answer.

        Raises:
            FailureHelperError: When there is no answer.
            RunStopped: When a limit was reached and nothing was found.
        """
        ...
