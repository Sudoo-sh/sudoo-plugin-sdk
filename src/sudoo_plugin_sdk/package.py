"""The .sudoo package: what goes in it, and how it is written so the same sources always give the same bytes.

A package is a ZIP archive with manifest.json at its root:

    manifest.json        required
    pyproject.toml       the Python project (dependencies, entry points)
    README*, CHANGELOG*, LICENSE*
    the manifest's long_description_file, long_description_file_ar, icon and screenshots
    src/**               the plugin's code and the files it ships (theme tokens, templates, web bundles)
    assets/**            other files the plugin reads at run time

A visual effect (type "effect") and a colour plugin (type "colours") are data only: no pyproject.toml and no src/.

Tests, caches and hidden files are left out. Files the hub refuses (keys, .env, repository data) stop the build.

Deterministic: entries sorted by path, every timestamp 1980-01-01 00:00:00, permissions 0644, no directory entries,
no extra fields and no archive comment. Entries are stored (not compressed) by default, so the bytes do not depend
on the zlib build either; `compress=True` uses deflate at level 9, deterministic for one zlib build.
"""

from __future__ import annotations

import fnmatch
import io
import os
import stat
import tempfile
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from sudoo_plugin_sdk.manifest import DATA_ONLY_TYPES, MANIFEST_NAME, Manifest, parse_manifest
from sudoo_plugin_sdk.signing import sha256_of

# The file extension of a package.
EXTENSION = ".sudoo"
# The timestamp written for every file in a package: 1980-01-01 00:00:00.
FIXED_TIME = (1980, 1, 1, 0, 0, 0)
# The permission bits written for every file in a package: a regular file, mode 0644.
FILE_MODE = 0o100644
# The hub's limits (hub.sudoo.sh defaults): larger packages are refused there.
# The largest package the hub accepts, in bytes (25 MB).
MAX_PACKAGE_BYTES = 25 * 1024 * 1024
# The most files the hub accepts in a package.
MAX_PACKAGE_FILES = 5000
# The most bytes the files of a package may add up to (200 MB).
MAX_UNPACKED_BYTES = 200 * 1024 * 1024

# The hub's forbidden_files check: any of these fails the submission.
FORBIDDEN: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "id_rsa",
    "id_ed25519",
    "*.kdbx",
    ".git/*",
    ".hg/*",
    ".svn/*",
    ".ssh/*",
    ".aws/*",
    ".npmrc",
    ".pypirc",
    ".netrc",
)
# Compiled or native files: allowed, but the hub flags them for the reviewer.
COMPILED: tuple[str, ...] = ("*.so", "*.dll", "*.dylib", "*.exe", "*.bin")
# Left out silently: caches and editor files.
# Folders that are left out of a package without a message.
IGNORED_DIRS = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules"})
# File name patterns that are left out of a package without a message.
IGNORED_FILES: tuple[str, ...] = ("*.pyc", "*.pyo", ".DS_Store", "Thumbs.db", "*~", "*.swp")
# Patterns of the files in the project's root that go into the package.
TOP_LEVEL_FILES: tuple[str, ...] = ("pyproject.toml", "README*", "CHANGELOG*", "LICENSE*", "NOTICE*")
# The folders of the project whose files go into the package.
TREES: tuple[str, ...] = ("src", "assets")


class PackError(ValueError):
    """The package cannot be built; the message lists what to fix."""


@dataclass
class Contents:
    """What a package would hold, and what is wrong with it.

    Attributes:
        files: The files to include: archive name to file on disk.
        errors: Problems that stop the build.
        warnings: Problems that do not stop the build.
    """

    files: dict[str, Path] = field(default_factory=dict)  # archive name -> file on disk
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def matches(name: str, patterns: Sequence[str]) -> bool:
    """Tell whether a path matches any pattern.

    A path matches "x/*" when it is anywhere under a folder x; other patterns match by the base name (the hub's rule).

    Args:
        name: The path inside the package, with forward slashes.
        patterns: The patterns to try.

    Returns:
        True when one of them matches.
    """
    base, padded = name.rsplit("/", 1)[-1], "/" + name
    for pattern in patterns:
        if pattern.endswith("/*"):
            if "/" + pattern[:-1] in padded:
                return True
        elif fnmatch.fnmatchcase(base, pattern):
            return True
    return False


def _walk(root: Path, folder: Path) -> Iterable[Path]:
    """List the files below a folder, sorted, skipping ignored folders and not following symbolic links to folders.

    Args:
        root: The project folder.
        folder: The folder to walk.

    Yields:
        Each path found.
    """
    for path in sorted(folder.iterdir()):
        if path.is_dir() and not path.is_symlink():
            if path.name in IGNORED_DIRS:
                continue
            yield from _walk(root, path)
        else:
            yield path


def _linked(project: Path, path: Path) -> bool:
    """Whether `path` (below the resolved `project`) is or goes through a symbolic link, or resolves outside it."""
    current = project
    for part in path.relative_to(project).parts:
        current = current / part
        if current.is_symlink():
            return True
    return not path.resolve().is_relative_to(project)


def collect(project: Path, manifest: Manifest) -> Contents:
    """Every file that goes into the package of `project`, with what is wrong."""
    contents = Contents()
    project = project.resolve()

    def add(path: Path, required: bool = False) -> None:
        """Check one file and add it to the contents, or record why not.

        Args:
            path: The file.
            required: When True a missing file is an error.
        """
        if not path.exists() and not path.is_symlink():
            if required:
                contents.errors.append(f"{path.relative_to(project).as_posix()} does not exist.")
            return
        name = path.relative_to(project).as_posix()
        if matches(name, FORBIDDEN):
            contents.errors.append(f"{name} must not be in a package (secrets or repository data).")
            return
        if _linked(project, path):
            contents.errors.append(f"{name} is or is inside a symbolic link; packages hold plain files only.")
            return
        if not stat.S_ISREG(path.stat().st_mode):
            contents.errors.append(f"{name} is not a plain file.")
            return
        if matches(name, IGNORED_FILES) or any(part.startswith(".") for part in name.split("/")):
            return
        if matches(name, COMPILED):
            contents.warnings.append(f"{name} is compiled or native code; the hub flags it for the reviewer.")
        contents.files[name] = path

    data_only = manifest.type in DATA_ONLY_TYPES
    add(project / MANIFEST_NAME, required=True)
    for pattern in TOP_LEVEL_FILES:
        if data_only and pattern == "pyproject.toml":
            continue
        for path in sorted(project.glob(pattern)):
            if path.is_file():
                add(path)
    texts = [manifest.long_description_file, manifest.long_description_file_ar]
    for relative in [*texts, manifest.icon, *manifest.screenshots]:
        if relative:
            add(project / relative, required=True)
    for tree in ("assets",) if data_only else TREES:
        folder = project / tree
        if folder.is_symlink():
            contents.errors.append(f"{tree}/ is a symbolic link; packages hold plain files only.")
            continue
        if folder.is_dir():
            for path in _walk(project, folder):
                add(path)
    if data_only:
        if (project / "src").exists():
            contents.errors.append(f"A {DATA_ONLY_TYPES[manifest.type]} is data only: remove src/.")
    elif not any(name.startswith("src/") for name in contents.files):
        contents.errors.append("src/ is empty: the plugin's code (and a theme's files) go there.")
    if len(contents.files) > MAX_PACKAGE_FILES:
        contents.errors.append(f"More than {MAX_PACKAGE_FILES} files.")
    total = sum(path.stat().st_size for path in contents.files.values())
    if total > MAX_UNPACKED_BYTES:
        contents.errors.append(f"The files add up to more than {MAX_UNPACKED_BYTES // (1024 * 1024)} MB.")
    return contents


def build(files: dict[str, Path], *, compress: bool = False) -> bytes:
    """The archive of `files` (archive name -> path), byte for byte the same for the same files."""
    buffer = io.BytesIO()
    method = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    with zipfile.ZipFile(buffer, "w", compression=method) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            info.compress_type = method
            info.create_system = 3  # Unix, so the permission bits below are read
            info.external_attr = FILE_MODE << 16
            archive.writestr(
                info, files[name].read_bytes(), compress_type=method, compresslevel=9 if compress else None
            )
    return buffer.getvalue()


@dataclass(frozen=True)
class Packed:
    """The result of building a package.

    Attributes:
        path: Where the package was written.
        sha256: The package's SHA-256, as hex.
        size: The package's size in bytes.
        files: How many files it holds.
        warnings: The warnings of the build.
    """

    path: Path
    sha256: str
    size: int
    files: int
    warnings: tuple[str, ...]


def package_name(manifest: Manifest) -> str:
    """The file name of a plugin's package.

    Args:
        manifest: The plugin's manifest.

    Returns:
        "<id>-<version>.sudoo".
    """
    return f"{manifest.id}-{manifest.version}{EXTENSION}"


def _write_new(target: Path, data: bytes) -> None:
    """Write a file under a name, in place of whatever has that name; a symbolic link there is replaced, not followed.

    Args:
        target: The file to write.
        data: Its content.
    """
    descriptor, name = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
        umask = os.umask(0)
        os.umask(umask)
        temporary.chmod(0o666 & ~umask)  # as an ordinary new file; mkstemp makes it private
        temporary.replace(target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def pack(project: Path, manifest: Manifest, out_dir: Path | None = None, *, compress: bool = False) -> Packed:
    """Write dist/<id>-<version>.sudoo (or into `out_dir`); PackError lists what stops it.

    Args:
        project: The plugin's folder.
        manifest: The plugin's manifest.
        out_dir: The folder to write to; the project's "dist" folder when None.
        compress: True to deflate the entries instead of storing them.

    Returns:
        Facts about the package written.

    Raises:
        PackError: When the contents have errors, the package is larger than `MAX_PACKAGE_BYTES`, or the project's
            "dist" is a symbolic link.

    Side effects:
        Creates the folder if needed and writes the package file.
    """
    contents = collect(project, manifest)
    if contents.errors:
        raise PackError("\n".join(contents.errors))
    data = build(contents.files, compress=compress)
    if len(data) > MAX_PACKAGE_BYTES:
        raise PackError(f"The package is larger than {MAX_PACKAGE_BYTES // (1024 * 1024)} MB.")
    target_dir = out_dir if out_dir is not None else project / "dist"
    if out_dir is None and target_dir.is_symlink():
        raise PackError("dist/ is a symbolic link; remove it, or name the folder to write to with --out.")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / package_name(manifest)
    _write_new(target, data)
    return Packed(target, sha256_of(data), len(data), len(contents.files), tuple(contents.warnings))


def read_manifest(package: Path | bytes) -> Manifest:
    """The manifest inside a package (ValueError when there is none or it is not valid)."""
    source = io.BytesIO(package) if isinstance(package, bytes) else package
    try:
        with zipfile.ZipFile(source) as archive:
            try:
                info = archive.getinfo(MANIFEST_NAME)
            except KeyError:
                raise ValueError("The package has no manifest.json at its root.") from None
            with archive.open(info) as fh:
                return parse_manifest(fh.read(64 * 1024 + 1))
    except zipfile.BadZipFile:
        raise ValueError("The file is not a .sudoo package (ZIP).") from None
