# Packaged builds

The tool frozen with its Python and its libraries, for a reviewer who should not have to install Python.
One folder per build, never one file.

| system | what is made | from |
|---|---|---|
| Windows x64 | `xl-eyes-<v>-windows-x64.zip` (unzip, run `xl-eyes.exe`) and `…-windows-x64-setup.exe` (per-user installer) | `dist/xl-eyes/` |
| macOS, Apple silicon / Intel | `xl-eyes-<v>-macos-arm64.dmg`, `…-macos-x86_64.dmg` | `dist/xl-eyes.app` |

`.github/workflows/packaged-builds.yml` builds, tests and uploads all of them as the run's artifacts — on `main`,
by hand, and on any branch named `packaging/…`.

## One tool, two forms

The command-line install (`pip install …`, `pxrd gui`) is the reference and stays supported: reviewers have it.
A packaged build is the SAME code frozen, never a second edition. What keeps the two from drifting:

- **Nothing is listed twice.** The spec packs every module under `pxrd_review/` and the data files named by
  `[tool.setuptools.package-data]` in `pyproject.toml` — the table the wheel is built from. The exe's `-m` list is
  `cli.MODULE`. A feature added for one form is in the other the same day.
- **`pxrd manifest`** (both forms) prints what a copy is: version, commands, modules, window routes, every data
  file's SHA-256, the libraries. `smoke.py` requires a build's manifest to equal its source's.
- **The same checks on both.** `smoke.py --installed "$(which pxrd)"` runs the feature checks on a pip install; the
  workflow's `command-line` job does it on Linux, Windows and macOS — on the oldest supported Python, the one the
  builds freeze and the newest — with the libraries pip resolves that day, and again every Monday.
- **The same PyMuPDF.** `pyproject.toml` holds pip below 2 and `pin.py` pins the same 1.x for the builds
  (`pin.py --check` holds the two in step; the reasons are in `pin.py`).
- **Upgrades are tried, not assumed.** The `upgrade` job installs an old release (the latest, and 0.11.0), uses
  it, upgrades to the code under test, and runs `upgrade_test.py`: the remembered folder, the reviewed copies and
  a file kept beside them must survive, and the upgraded copy must pass what a fresh install passes.
- **Unit tests** (`tests.test_exe.OneTool`): a module the tool starts by itself must be startable in a packaged
  build; a data file must be covered by a package-data pattern; `pin.py --check` fails when a dependency of
  `pyproject.toml` is not pinned for the build.

Adding a feature therefore needs nothing here — unless it adds a dependency (pin it: `pin.py`), a data file
outside the package-data patterns (extend them in `pyproject.toml`), or starts a new module by itself
(`cli.MODULE`).

## A release

An installed copy follows RELEASES (`pxrd update`, the window's Update now: the latest release's wheel, checked
against its SHA-256); `main` reaches nobody by itself. So a release is the one moment anything ships — and its
version must be higher than the last one's, or pip installs nothing and no upgrade is offered.

Publishing a GitHub release runs the workflow on its tag. Only when every leg of `build`, `command-line` and
`upgrade` passed does the `attach` job add the four packaged files and `SHA256SUMS-packaged.txt` to the release — after
checking that the code's version is the tag's, that exactly the expected files exist, and that each matches its
SHA-256. So:

1. release as INSTALL.md says (wheel, tag, `gh release create`);
2. watch **Actions > Packaged builds** for that release: all jobs green, then the files appear on the release page;
3. if a leg failed, nothing was attached — fix, and re-run the workflow for the release (`gh run rerun`).

Checked on every build, as built: `selftest` (13), the manifest against the source and the pins, what is packed,
the refusals, a planted module, a review written, the window's gate / CSRF / bind address / path handling, a pdf
read and rendered in a worker, an entry rerun by the exe starting itself, an update that installs nothing, a kill
that leaves no process, a double-click from a drive root; then the launch as a person makes it (LaunchServices /
a console of its own), the unit suite on the pinned libraries, the installer installed and uninstalled, the zip
unpacked and tested again, the disk image verified and run read-only.

## By hand

```
python -m venv .venv-build && . .venv-build/bin/activate          # Windows: .venv-build\Scripts\activate
pip install --require-hashes --only-binary :all: -r packaging/requirements-build.txt
pyinstaller packaging/pxrd.spec --noconfirm
python packaging/smoke.py dist/xl-eyes.app/Contents/MacOS/xl-eyes # Windows: dist\xl-eyes\xl-eyes.exe
python packaging/package.py                                        # -> dist/out/
```

## The files

- `pxrd.spec` — what is packed, listed: every module under `pxrd_review/`, the data files `pyproject.toml` ships,
  the licences. Nothing is discovered by sweeping the folder.
- `pxrd_entry.py` — the frozen script; hands over to `pxrd_review/exe.py` (the dispatch, `selftest`).
- `requirements-build.txt` — every wheel of a build, by version and SHA-256. Written by `pin.py`; to move a
  version edit `PINS` there, run it, rebuild, and run the smoke test and the unit suite on the result.
  PyMuPDF is held below 2.0 on purpose (see `pin.py`).
- `smoke.py` — the gate. The frozen tool, as built: it works (`selftest`, a review written, the window serving,
  reading a pdf in a worker, rerunning an entry by starting itself), it is not a Python interpreter, a module
  planted beside it is never imported, the window answers nobody but its own page, nothing private is packed,
  and killing it leaves no process behind.
- `upgrade_test.py` — the upgrade from an old release, before and after (see above).
- `package.py` — the zip / the .dmg and their SHA-256. `windows-installer.iss` — the installer (Inno Setup).
- `README-windows.txt`, `README-macos.txt` — the read-me a reviewer finds in the download. `THIRD-PARTY.txt` —
  what is bundled, under which licence (PyMuPDF is AGPL-3.0, so a build is distributed under it; the source is
  this repository).

## What a packaged build does differently

- `xl-eyes.exe` with no arguments opens the review window; a folder dropped on it opens that folder.
- It starts its own modules (`-m pxrd_review.…`, the GUI's Rerun) and nothing else.
- It never upgrades itself: the version chip compares with the latest RELEASE and links the download.
- State (settings, caches, the Mindat key) is in `~/.pxrd_review`, never in the bundle.

## Not done

The builds are not code-signed. Windows shows SmartScreen's "protected your PC" once, macOS refuses the first
launch until it is allowed in System Settings > Privacy & Security. The read-me in each download says so, and
each download has a published SHA-256.
