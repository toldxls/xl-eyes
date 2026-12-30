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
  builds freeze and the newest — with the libraries pip resolves that day, and again every Monday (Linux and
  Windows then; the Mac leg is the last steps of the Apple-silicon `build` job).
- **The same line of PyMuPDF.** `pyproject.toml` holds pip below 2 and `pin.py` pins the newest 1.x for the builds
  (`pin.py --check` holds the two in step; the reasons, and where the versions still differ — Python 3.9, an old
  macOS, a copy installed earlier — are in `pin.py`).
- **The code itself.** `pxrd manifest` carries one digest of every `.py`; the spec writes it into a build at the
  moment it packs the sources, so a build made from other code than its tag does not look like it.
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

A release reaches people at two switches, and one command throws both, after every check:

- a tool of **0.23 or later** — the command-line install and the packaged build alike — follows the release marked
  **Latest** (`pxrd update`, Update now: the release's wheel or build, by its SHA-256 — no hash, no install);
- a tool of **0.22.1 or older** follows `main`, by its version number.

```
python packaging/release.py start --notes notes.md     # the release commit: pushed as release/<v> and v<v>, published as a PRE-RELEASE
python packaging/release.py finish <version>           # the gate passed whole: main -> the release commit, the release -> Latest
```

Between the two, the gate (`packaged-builds.yml`) runs on the tag. Nothing in it marks a release or touches `main`:

| job | what it settles |
|---|---|
| `hold` | the release IS a pre-release, whatever it was published as (one published without the flag is offered to every tool at once) |
| `unit` | the Linux unit suite on three Pythons (`ci.yml`), with the XML / zip / worker invariants |
| `wheel` | the wheel BUILT here from the tag with the pinned setuptools: one, named for the version, exactly the modules git tracks, installed clean and put through the smoke test; and that the updater would find its hash |
| `command-line` | a fresh `pip install` on Linux and Windows × the oldest, the frozen and the newest Python (on a Mac the same steps end the Apple-silicon `build` job) |
| `upgrade` | an old release installed, used, upgraded: state kept, the new code in place, the copies written anew |
| `build` | the three packaged builds, each tested as built, launched as a person launches it, packed, tested again as packed, and made to replace ITSELF from its own download. The Apple-silicon job then runs the pinned unit suite and the command-line install as well, each in a fresh copy of the commit: a run asks GitHub for ONE Apple-silicon Mac, not three |
| `pinned-unit` | the unit suite on exactly the libraries a build freezes, on Windows and the Intel Mac (on Apple silicon it is a step of `build`) |
| `attach` | only if ALL of the above passed: the wheel and the four builds verified against their checksums, the tag still the commit that was built — attached (a file already there must be this run's, byte for byte), and the hash-pinned install line written at the end of the notes |
| `self-update` | each build updates itself from the release over the network (`selfupdate_test.py --live`), and — from the newest earlier release that passed its own gate — the window's Update now brings an older build to this one; a command-line install does the same with `pxrd update` |
| `ready` | says so. Marks nothing |

`release.py finish` then reads that run — every job, by name and number (`REQUIRED`; `tests.test_workflows` holds the
list to the workflow), for the commit the tag still names — and the release's six files (the four builds, the wheel, one `SHA256SUMS.txt` that
lists all five), each under its display name (`release.py` `LABELS`), against their published
checksums; refuses if `main` has moved away or a newer release is already Latest; and only then pushes `main`
(fast-forward, never forced) and marks the release Latest, and confirms both. A release candidate is checked the
same way and left a pre-release, `main` untouched. Never put an `rc` number on `main`.

A clean gate takes about five minutes. A failed one leaves a pre-release nobody is offered: fix it and release again
under a NEW version — a re-run rebuilds the same commit, and a tag is never moved. `self-update` is a workflow of its
own (`self-update.yml`): a `packaging/…` branch rehearses it against the newest release that has builds (this branch's
test, that release's files), and it can be run by hand for any release once the file is on `main`. A job GitHub never
gave a machine ("The job was not acquired by Runner …": its Apple-silicon machines are at times short) is no verdict:
`rerun-unstarted.yml` runs exactly those jobs again (one request for all of them; not when a job ran and failed),
once, at once. Two tries are enough for a push: a run that finds no machine twice is left as it is, and the next
change is checked anyway. Only a RELEASE is waited for, because it stays a pre-release until every job has run:
five reruns at most, the later ones after a wait (20 minutes, then half an hour each time, some three hours in
all); a run that somebody started again during a wait is left to them. By hand: `gh run rerun <id> --failed`.

The Monday run asks only what a week can change, and asks for no Mac: the installs on Linux and Windows that take
the libraries pip resolves that day (`command-line`, `upgrade`, `unit`, the wheel) and, in the wheel's job, the pins
against PyPI (`pin.py --verify`, `--outdated`). The three builds and the unit suite on the pinned libraries sit it
out — the same commit and the same wheels by hash answered when the commit was pushed — and so does the install on
a Mac (the `command-line` job's steps, run at the end of the Apple-silicon `build` job and left out with it).
What that gives up: a change in GitHub's build machines (a new macOS or Windows image), or a library whose Mac
wheel alone is bad, is met by the next push or the next release's gate, not on the Monday before.

Checked on every build, as built: `selftest` (13), the manifest against the source and the pins (modules, code
digest, routes, data bytes, library versions), what is packed and the licences in it, the refusals, a planted
module, a review that reads the paper, the window's gate / cookie / Host / CSRF / bind address / path handling
and how soon it answers, a pdf read and rendered in a worker, an entry rerun by the exe starting itself, a kill
that leaves no process, a double-click from a folder that holds a batch, a bundle left byte-for-byte as it was;
then the launch as a person makes it (LaunchServices / a console of its own), the unit suite on the pinned
libraries, the installer installed, installed over itself and uninstalled, the zip unpacked and tested again,
the disk image verified and run read-only.

## By hand

```
python -m venv .venv-build && . .venv-build/bin/activate          # Windows: .venv-build\Scripts\activate
pip install --require-hashes --only-binary :all: -r packaging/requirements-build.txt
python packaging/pin.py --check                                    # the file is PINS, and pyproject.toml's dependencies are all in it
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
  `--check` (offline) refuses a line that is not in PINS, a dependency of `pyproject.toml` that is not pinned,
  and a pin the project's own range does not allow; `--verify` compares every hash with PyPI; `--outdated`
  lists pins that have a newer release — the Monday run prints them as warnings (a library's security release
  should not wait for someone to look). PyMuPDF is held below 2.0 on purpose (see `pin.py`).
- `licenses/` — the AGPL-3.0 and Apache-2.0 texts that go into every build. The spec adds each library's own
  licence file and Python's, and WRITES `THIRD-PARTY.txt` from the versions it actually packed.
- `icons/` — the app's icon: ONE drawing (`xl-eyes.svg`), and what `icons/make.py` makes of it (`.icns` for the
  macOS app, `.ico` for the Windows exe and installer, `pxrd_review/gui/static/favicon.png` for the browser tab,
  `xl-eyes.png` for the download page). To change the icon: replace the drawing, run `make.py`, copy
  `icons/xl-eyes.png` to `docs/icon.png`, commit.
- `../docs/` — the download page, served as the project's site (GitHub Pages, branch `main`, folder `/docs`): one
  button for the visitor's system, from the release GitHub marks Latest. Two files and no build step; it follows
  `main`, so it needs no release. `tests.test_download_page` runs it for each kind of visitor.
- `verify_assets.py` — the four packaged files of a release as a set: all there, nothing else, each matching the
  SHA-256 its own build recorded. The last check before anything is attached.
- `smoke.py` — the gate. The frozen tool, as built: it works (`selftest`, a review that pairs the paper and
  writes the finding, the window serving, reading a pdf in a worker, rerunning an entry by starting itself), it
  takes no interpreter command (`-m pip`, `-c`, a borrowed multiprocessing line), a module planted in the
  working folder is never imported, the window answers nobody but its own page (token, cookie, Host, Origin,
  bind address, paths), the licences are inside, nothing private is packed, and killing it leaves no process
  behind. Every line was written to FAIL on a named breakage: when adding one, break the product and watch it.
- `upgrade_test.py` — the upgrade from an old release, before and after (see above).
- `release.py` — the release in two commands (`start`, `finish`), and the two questions the workflows ask of the list of
  releases (`older`, `newest`). Its rules are functions of facts passed in: `tests.test_release`.
- `selfupdate_test.py <the .dmg / .zip>` — the build replacing ITSELF (`pxrd_review/selfupdate.py`): refused without
  the SHA-256 or with a wrong one, exchanged with the right one (`update --from-file`), and the end of the window's
  Update now alone — a window open on a port, the finish step, the tool answering again on the same port with the
  same token. `--live` does it against GitHub once the files are on the release.
- `package.py` — the zip / the .dmg and their SHA-256. `windows-installer.iss` — the installer (Inno Setup).
- `README-windows.txt`, `README-macos.txt` — the read-me a reviewer finds in the download. `THIRD-PARTY.txt` —
  what is bundled, under which licence (PyMuPDF is AGPL-3.0, so a build is distributed under it; the source is
  this repository).

## What a packaged build does differently

- `xl-eyes.exe` with no arguments opens the review window; a folder dropped on it opens that folder.
- It starts its own modules (`paths.module_argv`: for a build `-m pxrd_review.…`, the GUI's Rerun) and no other
  interpreter command. That is tidiness, not a security boundary: whoever can start it can start anything.
- It updates by REPLACING itself (`pxrd_review/selfupdate.py`), where the pip install runs pip — the same
  `update`, the same Update now. The release's build for this system is downloaded, checked against the SHA-256
  the release publishes (none, no update), unpacked beside the copy and asked for its `selftest`; nothing of the
  running copy is touched until then. The NEW copy's finish step (`update --finish`, refused to any other copy)
  waits for the tool to close, copies the new entries beside the old ones (`.xl-eyes-new`), then exchanges them
  entry by entry with two renames (the old into `.xl-eyes-old`), asks the result for its version — anything
  wrong and the old entries go back — and opens the tool again on the same port. macOS: the
  app in its folder (not from the disk image, not while macOS runs it from a translocated place); Windows: the
  exe and `_internal` in their folder, the installer's own files left alone, the version Windows lists kept
  true. Where it cannot, or when it fails, the chip links the download as before. `PXRD_UPDATE_PRE=1` /
  `update --pre` count release candidates (to try one); `update --from-file F --sha256 H` is the build's test.
  `PXRD_GITHUB_TOKEN`, when set, goes with the release question to api.github.com and nowhere else: GitHub rations
  anonymous questions per address, and a build machine's shared address is refused (the `self-update` job sets it).
- State (settings, caches, the Mindat key) is in `~/.pxrd_review`, never in the bundle.

## Not done

- **Not code-signed.** Windows shows SmartScreen's "protected your PC", macOS refuses the first launch until it is
  allowed in System Settings > Privacy & Security — once per version. On a managed machine (AppLocker, Smart App
  Control, a managed Mac) there may be no way past it: the read-mes say so and point to the pip install.
- **The frozen Python is named in two places that must agree**: `FROZEN` in `pin.py` (which wheels are pinned) and
  `python-version` of the `build` and `pinned-unit` jobs (`tests.test_workflows` holds them together). It is the
  current release line, 3.15, so that the interpreter inside a build still gets security releases; moving it is
  those two lines, `python packaging/pin.py` for the hashes, and a full run — plus the private regression suite
  through a build frozen with it, which only a machine with the fixtures can run.
- **Not reproducible** byte for byte.
- **Never run on a machine that is not a build runner**: an old Windows, a locked-down office PC. One reviewer
  per system should try a release candidate before a release is announced.
