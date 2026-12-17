# Installing & running the PXRD review tool

Step-by-step for ICDD reviewers, written for **Windows** (macOS/Linux notes at the end).
No programming needed — you type a few commands into the black Command Prompt window.

**You do NOT need a Mindat API key.** A Mindat snapshot ships inside the tool, so the
classification / chemistry / cell cross-checks work as soon as it is installed. (Older
instructions told you to ask for `mindat_ima.json` / `mindat_struct.json` and copy them into a
`.cache` folder by hand — **that is no longer necessary**; skip it.)

---

## 1. Install Python (once)

Either of these works. **Whichever you use, Python must be added to your PATH** — that is the
step people miss, and nothing works without it.

**Option A — Python Install Manager (Microsoft Store).** Get it from
<https://apps.microsoft.com/detail/9nq7512cxl7t>, run it, and when it asks
**"Allow longer names"**, **"Configure directory / add PATHs"** and **"Add Python runtime"**,
answer **Y** and press Enter each time.

**Option B — python.org.** Download the latest Python 3 from
<https://www.python.org/downloads/>, run the installer, and on the very first screen
**tick "Add python.exe to PATH"**.

**Check it worked.** Open a **new** Command Prompt (Start menu → type `cmd`) and run:
```
python --version
pip --version
```
Both should print a version. If you get `'python' is not recognized…`, PATH wasn't set — redo
the step above and open a **new** Command Prompt.

> On Windows the command is **`python`**. (`python3` is a macOS/Linux name; it usually does not
> exist on Windows.)

---

## 2. Install the tool

**The latest version is always on the Releases page:**

### **<https://github.com/toldxls/xl-eyes/releases/latest>**

That link always resolves to the newest release. Nothing gets emailed, and there is no files
site to check. You do **not** need a GitHub account.

> ⚠️ **Never paste an install command that names a version** (`v0.2.9`, `…-0.3.0.whl`, a
> `#sha256=…`) out of an old message, an old copy of this file, or a chat history — it will
> quietly install **that old version**. Always take the command from the release page above.

### A — the install line of the latest release (recommended)

Open the release page above. Its notes END with one ready-to-paste line that starts with
`pip install --upgrade "https://github.com/toldxls/xl-eyes/…` and ends with `#sha256=<a long fingerprint>"`.
Copy it **from the page** (not from here: the version and the fingerprint are that release's) and paste it into the
Command Prompt. You do **not** need `git` installed.

> **Why from the release.** A release is a version that was tagged and published with its fingerprint: pip
> refuses the install if a single byte of the download differs from it. It is marked **Latest** only after it
> was checked on every system. The tool itself upgrades the same way (see *Upgrading* below).
>
> There is also a development copy — `pip install --upgrade "https://github.com/toldxls/xl-eyes/archive/refs/heads/main.zip"`.
> It is whatever was last worked on, between releases, and nothing has vouched for it. Use it only when you are
> asked to try a fix.

### B — download the wheel from the release (if you prefer to see the file)

On the Releases page, under **Assets**, download the file ending in **`.whl`**. Then in a
Command Prompt type `pip install --upgrade ` (with the trailing space), **drag the `.whl` file**
into the window, and press Enter:
```
pip install --upgrade "C:\Users\You\Downloads\pxrd_review-<version>-py3-none-any.whl"
```
That is also how you upgrade: download the newer `.whl` and run the same command.

*Optional integrity check:* the release also lists `SHA256SUMS.txt`. To confirm the download
isn't corrupted, run `certutil -hashfile "<the .whl file>" SHA256` and compare the long hex
string with the one in that file (or in the release notes).

### C — install from the source folder

Prefer to see the files? On the Releases page (or the repository page → green **`Code`** button)
choose **Source code (zip)**, unzip it (right-click → *Extract All…*), then in a Command Prompt
go into the unzipped folder and install with `.` (a dot — it means "the folder I am in"):
```
cd Desktop\xl-eyes-<version>
pip install -e .
```
*(Tip: type `cd ` then drag the folder into the window to fill in the path.)*

The first install needs internet — pip fetches the libraries the tool depends on.

### Upgrading

Two ways, both fine:

- In a Command Prompt: **`pxrd update`**. It looks at GitHub, says whether there is a newer
  **release**, and installs that release's wheel — pip checks its fingerprint (a second window runs
  pip; close it when it says *Done*). When nothing is newer it installs nothing. `pxrd update --check`
  only looks.
- Or paste the install line of the newest release (**A**).

A tool of version 0.22.1 or older upgrades from the development copy instead (that is how it was built);
after that one upgrade it follows the releases. `pxrd update --force` puts the latest release back over a
copy that was moved to the development version to try a fix.

You do not have to remember to look: the tool's header shows its version (top right), and the chip
turns **amber** with an arrow — `⬆ v0.5.1 → 0.5.2` — when GitHub has something newer. Click it and
press **Update now**: a small window installs the new version after the tool closes, the tool
reopens by itself, and the page you had open reloads. No typing needed.

### Check it installed

```
pxrd --version
```
It should print `pxrd-review <version>` — and that version should match the one marked
**`Latest`** on the [Releases page](https://github.com/toldxls/xl-eyes/releases). If it
is older, the upgrade didn't take: re-run the install command and reopen the Command Prompt.

**If it says `'pxrd' is not recognized`:** first close and reopen the Command Prompt. If it
still isn't found, Python's Scripts folder isn't on your PATH — you don't need to fix that,
just use the longer form everywhere below:

| short (preferred) | longer form that always works |
|---|---|
| `pxrd gui "C:\path\to\entries"` | `python -m pxrd_review.gui.review_gui "C:\path\to\entries"` |
| `pxrd review "C:\path\to\entries"` | `python -m pxrd_review.annotate_review "C:\path\to\entries"` |

---

## 3. Run it

```
pxrd gui "C:\Users\You\Desktop\2028_PART1"
```
Point it at the folder holding the entry `.docx` **and** the paper `.pdf` files. **Keep the
quotes** — paths with spaces break without them. It opens the review window in your browser.
The folder is remembered, so afterwards a bare `pxrd gui` reopens it.

Longer form if `pxrd` isn't recognized:
```
python -m pxrd_review.gui.review_gui "C:\Users\You\Desktop\2028_PART1"
```

### Using the review window

- **Left** — the entry list. Click an entry to open it.
- **Middle** — the paper (`.pdf`) or the transcription (`docx`); use the toggle to switch.
- **Right** — what the docx, the `.cif`/`.dft` and Mindat say, side by side.
- **Findings** — each one has **`? look`**, which jumps to the evidence: on the `.pdf` it
  scrolls to the passage; on the `docx` it lands on the exact cell. Then **`✓ confirm`** or
  **`✗ dismiss`**, and add a note if you want.
- **`Rerun entry ▸`** writes the corrected docx for that entry into the `review_out` subfolder,
  applying your triage. **`Rerun all ▸`** does the whole batch when you're finished.
- **`Export triage`** is separate and optional: it writes a plain-text summary of your
  decisions (`review_out\triage_report.txt`). It does **not** write the docx — the Rerun
  buttons do that. **`Import triage`** reads such a report from another reviewer back in
  (their verdicts land on the matching findings; yours are kept).

**Your source files are never modified.** Everything the tool writes goes into a `review_out`
subfolder, as *copies* with Word comments and yellow highlights. Your own manual edits to those
copies are preserved across reruns (a timestamped backup is kept in `review_out\.edit_backup`).

**One correction is written for you — as a tracked change.** If a reference title is in Title
Case (`a New Mineral From the Burro Mine`) where ICDD style is sentence case, the tool corrects it
in the **copy** as a **Word tracked change**. Open the docx in Word and you will see it marked in
the Reference cell: click **Accept** to keep it or **Reject** to put the original back — exactly
as you would with another reviewer's edit. It never overwrites a cell **you** have already edited,
and it never changes anything but the capitalisation. Every other finding is a comment for you to
act on; this is the only one the tool writes.

---

## 4. Where a paper's text goes

**Every paper is parsed on your machine.** The tool reads a paper's tables and sentences with its own
code; nothing about a paper — not the file, not its text, not a value read from it — is sent to any
outside service. The only network calls the tool makes are to the Mindat API for the mineral-species
cache, to GitHub for the version check, and — only when `pxrd rruff --fetch` or the spectrum window's
`fetch from rruff.net…` button is used — a download of RRUFF's public spectra from rruff.net (`PXRD_NO_UPDATE_CHECK=1`
turns the version check off); nothing of a paper or a spectrum is ever sent anywhere.

## 5. Mindat API key — optional

**Skip this unless you want fresher Mindat data.** The tool ships with a Mindat snapshot and
works fully offline without a key; the header tells you how old that snapshot is. A key only
lets the tool refresh it automatically.

Get a key from your **mindat.org** account page, then in a Command Prompt:
```
setx MINDAT_API_KEY "YOUR_MINDAT_TOKEN"
```
Close and reopen the Command Prompt (the variable only exists in new windows). This survives
reboots and upgrades — set it once.

Check it and see what data you have:
```
python -m pxrd_review.mindat --status
```

---

## Troubleshooting

| what you see | what to do |
|---|---|
| `'python' is not recognized` | Python isn't on PATH — redo step 1, then open a **new** Command Prompt. |
| `'pxrd' is not recognized` | Reopen the Command Prompt; if it persists, use the `python -m …` long forms above. |
| `'python3' is not recognized` | On Windows the command is `python`, not `python3`. |
| The path has spaces and it fails | Put **double quotes** around the whole path. |
| A docx won't open / "locked" | Close the file in Word (and the Explorer preview pane), then rerun. |
| `mindat cache: MISSING` in the header | Reinstall — the snapshot ships inside the package. |
| After an upgrade pip prints a red `ERROR: pip's dependency resolver … pymupdf4llm … requires pymupdf==2.2` | Expected once, and harmless: the upgrade DID install. A copy installed in late 2026 had picked up a newer PDF library with two add-ons the tool never uses; the tool now stays on the earlier line of that library, and pip remarks that the add-ons no longer match. To tidy up (optional): `pip uninstall pymupdf4llm pymupdf-layout onnxruntime`. |

**Upgrades never touch your data.** The API key, the caches, your entries folders and every
`review_out\` folder (triage, edited docx) live outside the installed package and survive every
upgrade untouched.
One exception: a tool run from an unzipped source folder (`pip install -e .`, option C) keeps its
API key file and caches inside that folder. After `pxrd update` they are looked for in
`%USERPROFILE%\.pxrd_review` — copy `.mindat_key` and `.cache` there once.

---

## macOS / Linux differences

Same steps, but use `python3` / `pip3` in the commands, check the fingerprint with
`shasum -a 256 <file>` instead of `certutil`, and set the key with
`export MINDAT_API_KEY="…"` in `~/.zshrc` (macOS) or `~/.bashrc` (Linux) instead of `setx`.
Developers working from a git checkout should use `pip install -e .` (see README "Setup") — an
editable install keeps its `.cache/` and `.mindat_key` at the repo root.

---

## Maintainer — cutting a release

> Every step matters. Reviewers install and upgrade from **`/releases/latest`** (the wheel and its
> SHA-256), and a tool of version 0.22.1 or older still upgrades from **`main`** — so a release that is
> not pushed, or that carries the wrong `.whl`, silently serves an **old tool**.
>
> **The version moves with every release.** An upgrade is offered, and pip installs the wheel, only when
> its version is HIGHER than the one installed: a wheel re-issued under the same number installs nothing.
> The workflow refuses a release whose tag is not the code's version or is not newer than every earlier
> release, and `tests.test_exe` fails when `pyproject.toml` and `pxrd_review/__init__.py` disagree.

1. **Refresh the bundled Mindat snapshot** (so reviewers with no API key get current data — and
   the type localities the GUI shows):
   ```
   python3 -m pxrd_review.mindat --refresh --bundle
   ```
   Commit `pxrd_review/data/`.

2. Bump the version in **both** `pyproject.toml` and `pxrd_review/__init__.py`; update
   `CHANGELOG.md`; run the regression suite (`pxrd check "<fixtures>"` — every case must PASS).

3. **Commit and push `main`.** An older tool (0.22.1 and before) upgrades from `main` the moment main's
   version is higher than its own, so the commit that moves the version must BE the release: bump the
   version in the last commit before the tag, never earlier, and never put a release-candidate number
   (`…rc1`) on `main` — the old updater takes it for newer than the release that follows.
   ```
   git commit -am "…"
   git push origin main
   ```

4. **Build the wheel into a folder of its own, `dist/<version>/`.** `python3 -m build` does *not*
   empty `dist/`, so a wheel built straight into it sits beside every earlier release's — and a
   `dist/*.whl` would then upload an **old** one as the new release's asset. Reviewers are told to
   download "the `.whl`", so they would install the old tool. One folder per version keeps the
   earlier wheels and makes the mix-up impossible:
   ```
   python3 -m build --wheel --outdir dist/<version>     # one-time: pip3 install build
   ls dist/<version>                                    # sanity: exactly ONE .whl, the new version
   python3 -m zipfile -l dist/<version>/*.whl | grep -c 'pxrd_review/.*\.py '
   git ls-files 'pxrd_review/*.py' | wc -l              # the two counts must be equal
   ```
   `build` stages the package in `build/lib` and never prunes it, so a module deleted from the
   repo since the last build is still packed into the wheel. If the counts differ, remove
   `build/` and build again.

5. **Checksum it** (both hashes go in the release notes), then tag — push that ONE tag by name:
   ```
   cd dist/<version> && shasum -a 256 pxrd_review-<version>-py3-none-any.whl > SHA256SUMS.txt && cd ../..
   git tag -a v<version> -m "v<version> — <headline>" && git push origin v<version>
   ```

6. **Publish the release**, attaching the wheel **and** `SHA256SUMS.txt`, and put BOTH hashes in
   the notes — INSTALL.md tells reviewers to verify against them:
   ```
   gh release create v<version> \
       dist/<version>/pxrd_review-<version>-py3-none-any.whl \
       dist/<version>/SHA256SUMS.txt \
       --prerelease --title "v<version> — <headline>" --notes "…"
   ```
   **Publish it as a pre-release** (`--prerelease`, not `--latest`): the workflow below marks it Latest
   itself, once every check passed — until then no reviewer is offered it.

   The notes **must** end with a ready-to-paste, hash-pinned install line — §2A sends reviewers here for
   it. Pin the **wheel** (an uploaded file never changes; a generated source archive can), with the hash
   that is in `SHA256SUMS.txt`:
   ```
   pip install --upgrade "https://github.com/toldxls/xl-eyes/releases/download/v<version>/pxrd_review-<version>-py3-none-any.whl#sha256=<hash>"
   ```
   and carry a line on licences: *"The packaged builds contain PyMuPDF and MuPDF and are distributed under
   the AGPL-3.0; THIRD-PARTY.txt inside each names every component and where its source is."*

   Publishing starts **Actions > Packaged builds** on the tag. That run checks the wheel just uploaded
   (its SHA-256, its version, and the same feature checks a build passes), builds and tests the Windows
   zip / installer and the two macOS disk images, attaches them, has each build update itself from the
   release as a reviewer's copy will — and only then marks the release **Latest**. Nothing to upload by hand. If a job fails, nothing is attached and the release stays a
   pre-release that no tool is offered: fix, and release again under a new version (`packaging/README.md`).
   GitHub's Apple-silicon runners are sometimes not available and cancel a job: `gh run rerun <id> --failed`.

7. **Verify what you actually published** — the check that catches every mistake above at once:
   ```
   gh release view v<version> --json assets -q '.assets[].name'    # the NEW wheel + SHA256SUMS.txt (+ the packaged builds, once the run is green)
   pxrd update --check                                             # from an installed older copy: must name the new version
   pxrd update && pxrd --version                                   # must print the new version
   ```
