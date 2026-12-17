# Packaged builds

The tool frozen with its Python and its libraries, for a reviewer who should not have to install Python.
One folder per build, never one file.

| system | what is made | from |
|---|---|---|
| Windows x64 | `pxrd-review-<v>-windows-x64.zip` (unzip, run `pxrd.exe`) and `…-windows-x64-setup.exe` (per-user installer) | `dist/pxrd-review/` |
| macOS, Apple silicon / Intel | `pxrd-review-<v>-macos-arm64.dmg`, `…-macos-x86_64.dmg` | `dist/pxrd-review.app` |

`.github/workflows/packaged-builds.yml` builds, tests and uploads all of them as the run's artifacts — on `main`,
by hand, and on any branch named `packaging/…`.

## By hand

```
python -m venv .venv-build && . .venv-build/bin/activate          # Windows: .venv-build\Scripts\activate
pip install --require-hashes --only-binary :all: -r packaging/requirements-build.txt
pyinstaller packaging/pxrd.spec --noconfirm
python packaging/smoke.py dist/pxrd-review.app/Contents/MacOS/pxrd # Windows: dist\pxrd-review\pxrd.exe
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
- `package.py` — the zip / the .dmg and their SHA-256. `windows-installer.iss` — the installer (Inno Setup).
- `README-windows.txt`, `README-macos.txt` — the read-me a reviewer finds in the download. `THIRD-PARTY.txt` —
  what is bundled, under which licence (PyMuPDF is AGPL-3.0, so a build is distributed under it; the source is
  this repository).

## What a packaged build does differently

- `pxrd.exe` with no arguments opens the review window; a folder dropped on it opens that folder.
- It starts its own modules (`-m pxrd_review.…`, the GUI's Rerun) and nothing else.
- It never upgrades itself: the version chip compares with the latest RELEASE and links the download.
- State (settings, caches, the Mindat key) is in `~/.pxrd_review`, never in the bundle.

## Not done

The builds are not code-signed. Windows shows SmartScreen's "protected your PC" once, macOS refuses the first
launch until it is allowed in System Settings > Privacy & Security. The read-me in each download says so, and
each download has a published SHA-256.
