# Changelog

All notable changes to the Sudoo.sh plugin SDK. Versions follow [semver](https://semver.org): before 1.0.0 a minor
version may change an interface; from 1.0.0 only a major version does. A plugin's `sdk_version` in manifest.json
says which SDK versions it was written for.

## Unreleased

### Added

- Visual effects: `settle.deep` (`height`, `minutes`), a layer that gets deeper while it snows, and `play` (`brush`,
  `balls`, `snowman`), what people may do with it. Both are optional; a description without them is checked as before.
  They need Sudoo.sh 3.17.0, so a package that uses them sets `min_sudoo_version` to it.
- Colour plugins: the type `colours`, for another colouring of the panel. It is data only, like a visual effect: a
  description in `assets/colours.json` with four numbers for dark and for light mode and at most one accent colour
  (`sudoo_plugin_sdk.colours`). `new`, `validate` and `pack` know it.

### Changed

- Theme checks read line ends, strings and `url()` as browsers do: a form feed or carriage return ends an unclosed string,
  `url()` is refused anywhere outside a comment, and a quoted value may not contain braces or semicolons.
- `pack` and `publish` write only inside the project's own `dist/`: a `dist/` that is a symbolic link is refused, and a
  link in the place of the package is replaced. `pack --out` still takes any folder.

## 0.2.0 - 2026-12-22

### Added

- Failure helpers: the type `failure_helper`, the entry-point group `sudoo.failure_helpers` and its interface
  (`FailureHelper`, `FailureEvidence`, `FailureRun`, `FailureAnswer` and the types they use). The panel hands over typed
  evidence about a failed build, check or instance, read-only files of the branch and a transport to the declared hosts,
  and gets back a structured answer. `testing.FakeRun` stands in for the panel.
- Manifest: `outbound` lists the hosts a plugin reaches through the panel, which adds the credential itself. Settings
  take `label_ar`, `description_ar`, `minimum`, `maximum`, `max_length` and `required`. New permission `code.read`. All of
  them are optional. The hub must accept the same fields before a plugin that uses them can be published;
  `tests/data/hub-manifest-schema.json` holds the schema it has to serve.

- Visual effects: the type `effect`, for decoration of the panel's pages (snow, leaves). It is data only, so its manifest
  has no entry points, permissions, settings, destinations or requirements, and its package holds `assets/effect.json`,
  the pictures it names and the texts about it. `sudoo_plugin_sdk.effect` has the format's checks, `validate` applies
  them, and `sudoo-plugin new effect <id>` writes a starter. In the manifest's JSON Schema `entry_points` is no longer
  required: it is checked by type.
- Manifest: `name_ar`, `description_ar`, `long_description_file_ar`, `countries`, `languages` and `odoo_versions`, which the
  hub already accepts. The model's JSON Schema is the hub's again.
- `FailureHelperError` takes `usage`, so that a question that failed is charged for what it used. `FailureErrorCode` is
  exported from `sudoo_plugin_sdk.plugins`.

### Changed

- `sudoo-plugin validate` reports as errors what makes a panel refuse a plugin: an SDK range it cannot read
  (`<1.0` instead of `<1.0.0`) or that leaves out this SDK, `[project.optional-dependencies]`, `requirements*.txt` with
  packages, and any dependency but the SDK.
- `testing.FakeInstances`, `FakeJobs` and `FakeDocs` answer in the panel's own shapes: `odoo.version`, `git.branch` and
  `settings` in an instance, sections with `pages` in the documentation, `html` instead of `text` in a page. Tests that read
  the old flat fields have to change.
- `sudoo.mcp` is no longer marked as planned: panels serve it at `/mcp`.

### Documentation

- README: the command table now lists every option (`pack` takes `--strict` and `--no-import`; `publish` takes
  `--no-import`). A new test, `tests/test_docs.py`, fails when the README misses a plugin type, entry-point group,
  interface, permission, command or option of the code, or when the "Panel" column of the group table, the
  required permissions or the version differ from the code.

### Fixed

- The signing tests pass the random base64url key as `--public-key=KEY`, so a key that starts with `-` is no longer read as an option (an occasional test failure); the README says to use that form.
- `sudoo-plugin new`: a new project's `sdk_version` and its `sudoo-plugin-sdk` dependency start at the first
  release of the running minor version (`>=0.1.0,<1.0.0` with SDK 0.1.1), not at the running patch
  (`>=0.1.1,<1.0.0`). Panels check `sdk_version` against the SDK contract they offer, and Sudoo.sh 3.6.0 offers
  0.1.0, so every plugin made with `new` and SDK 0.1.1 was refused at install ("needs plugin SDK >=0.1.1"). A
  patch release changes no interface.
- `sudoo-plugin new`: a new project installs the SDK from PyPI. The `[tool.uv.sources]` entry that took it from
  the Git repository's `main` branch (written before the SDK was on PyPI) is gone, so new projects no longer run
  unreleased SDK code.

### Changed

- Formatting and lint setup: black, ruff and mypy now run on every commit with pre-commit, and an `.editorconfig` is
  added. The existing code is unchanged. No behaviour change.
- Docstrings on every module, class, function and method (Google style), and ruff's docstring rules (`D`) so new
  code keeps them. Code is unchanged. `sudoo-plugin new` now copies a short description into every generated method
  stub.

## 0.1.1 - 2026-11-19

- `pack` and `publish`: a file is refused when any folder on its way is a symbolic link, or when it resolves
  outside the project, as a linked file already was. A linked `src/` or `assets/` is refused before it is read.
- `manifest`: entry-point groups, names and targets, version specifiers, licences and the other single-value
  formats are matched against the whole value, so a trailing newline is refused. The same applies to the
  package SHA-256 in `signing`, the plugin id in `new` and the e-mail accent.
- `Theme` tokens: comments are removed the way a browser reads them, so "/*" inside a quoted value starts no
  comment; a quoted value containing "/*" or "*/" is refused.
- `Theme` logo: an allow-list of SVG elements (shapes, text, gradients, clips, masks, simple filters) and
  presentation attributes. `<style>`, `style` attributes, elements outside the SVG namespace, editor attributes,
  comments, CDATA sections and any `url()` other than `url(#id)` are refused.

## 0.1.0 - 2026-11-19

First version, published on PyPI as `sudoo-plugin-sdk` (`pip install sudoo-plugin-sdk`).

- Packaging: complete PyPI metadata (licence expression `Apache-2.0`, project links, classifiers, `py.typed`) and a
  `publish.yml` workflow that builds the wheel and source archive on a GitHub release and uploads them to PyPI with
  trusted publishing and attestations (see RELEASING.md).

- `manifest`: the plugin manifest v1, a port of the hub's model with the same rules (14 permissions, `requires`,
  paid plugins, settings), and its JSON Schema (identical to `https://hub.sudoo.sh/schemas/plugin-manifest-v1.json`).
- `PluginContext` (settings, services, logger, data folder, the plugin's own storage, secrets and mail),
  `Caller`, `ServiceError` and the Protocols of the panel's service layer.
- `SudooPlugin` with the lifecycle hooks `on_install`, `on_enable`, `on_disable`, `on_uninstall`.
- Interfaces of the eight groups the panel loads today (exposure, add-on sources, update triggers, storage,
  authenticators, second factors, mailers, rate limiters) and of the groups planned for Sudoo.sh 2.0 (backups,
  notifications, instance hooks, dashboard widgets, web pages, background tasks, themes, API access, API routes,
  MCP, extensions).
- `Theme`: a tokens file checked against the panel's token names (light and dark, contrast), a logo SVG checked
  for scripts and outside references, and an e-mail accent.
- `sudoo-plugin` command: `new`, `validate`, `test`, `pack` (reproducible .sudoo packages), `verify` (the hub's
  Ed25519 statement), `publish` (the hub's developer endpoint, with `--dry-run`), `schema`, `types`.
- `sudoo_plugin_sdk.testing`: a fake panel (services, storage, secrets, mail) and pytest fixtures.
