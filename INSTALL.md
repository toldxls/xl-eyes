# Installing & running the PXRD review tool

Step-by-step for ICDD reviewers. There are two ways to have the tool, and they are the same tool:

- **Download the app** — the first section below. Nothing else to install, no commands. **Start here.**
- **Install it with Python** — sections 1 and 2. For those who already run it from the Command Prompt, or
  want to script it. Written for **Windows** (macOS/Linux notes at the end).

**You do NOT need a Mindat API key.** A Mindat snapshot ships inside the tool, so the
classification / chemistry / cell cross-checks work as soon as it is installed. (Older
instructions told you to ask for `mindat_ima.json` / `mindat_struct.json` and copy them into a
`.cache` folder by hand — **that is no longer necessary**; skip it.)

---

## Download the app (recommended)

Go to the download page — you do **not** need a GitHub account:

### **<https://toldxls.github.io/xl-eyes/>**

It offers the file for your computer as one button. (The same files are on the
[release page](https://github.com/toldxls/xl-eyes/releases/latest): the table at the top of its notes says which is
which. The files there marked "Not a download" are used by the tool itself.)

**Windows**
1. Download **`xl-eyes-<version>-windows-x64-setup.exe`** and run it. It installs for your own account: no
   administrator password is asked for.
2. Windows shows **"Windows protected your PC"** the first time (the app is not signed with a paid
   certificate). Click **More info**, then **Run anyway**.
3. Open **xl-eyes** from the Start menu. A window with some text opens, then your browser opens the review
   window. To stop the tool, close that text window (or the browser tab).

   *No installer wanted?* Download the **`.zip`** instead, unzip the **whole** folder anywhere, and double-click
   `xl-eyes.exe` inside it.

**Mac**
1. Download **`xl-eyes-<version>-macos-arm64.dmg`** for a Mac with Apple silicon (M1 and later), or
   **`…-macos-x86_64.dmg`** for an Intel Mac. (Apple menu → About This Mac says which.)
2. Open the file, and drag **xl-eyes** onto **Applications**.
3. Open xl-eyes from Applications. The first time, macOS says it could not verify the app: click **Done**
   (not Move to Trash), then open **System Settings → Privacy & Security**, scroll down, and click
   **Open Anyway**. This is asked once.
4. Your browser opens the review window. macOS may ask whether xl-eyes may read your Desktop or Documents
   folder — that is the folder of entries being opened: **Allow**. To stop the tool, close the browser tab.

**Then, on either system**
- Choose the folder that holds the entry `.docx` **and** the paper `.pdf` files. It is remembered next time.
- **Updating:** when a newer version exists, the version chip at the top right turns **amber**. Click it, then
  **Update now**. The tool downloads the new version, checks and tests it, replaces itself, and reopens on the
  same page. Nothing else to do.
- How to use the window: [Using the review window](#using-the-review-window) below. Where a paper's text
  goes (nowhere): section 4.

The app and the Python install are the same tool and keep their settings in the same place, so you can use
either — or move from one to the other — without losing anything.

---

## Or: install with Python (the command line)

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

*Optional integrity check:* the release also lists `SHA256SUMS.txt` (shown as "Not a download: checksums…"). To confirm the download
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

**With the app:** open xl-eyes (Start menu, or Applications) and choose the folder in the window.

**From the Command Prompt:**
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

Get a key from your **mindat.org** account page. Then, in the review window:
**⚙ (top right) → Mindat key** — paste the key and press **Save**. The tool asks Mindat whether it is
valid before keeping it, and a **Refresh Mindat data** button appears beside it. That is all: it works
the same in the app and the command-line install, and survives reboots and upgrades. (This panel is in
releases after 0.23.0; in 0.23.0 itself use the Command Prompt line below.)

The key is kept on your machine only (a file in the tool's own folder, readable by your account alone)
and is sent to nobody but Mindat. **Remove key** takes it away again.

The older way still works, and wins if both are set — in a Command Prompt:
```
setx MINDAT_API_KEY "YOUR_MINDAT_TOKEN"
```
(close and reopen the Command Prompt afterwards: the variable only exists in new windows).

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

> **One moment, for everybody, after every check.** A tool of 0.23 or later — the command-line install and the
> packaged build alike — follows the release marked **Latest**. A tool of 0.22.1 or older follows **`main`**, by its
> version number. So a release reaches people at two switches: `main` moving to the release commit, and the release
> being marked Latest. Both are thrown by ONE command, back to back, and that command refuses unless the whole gate
> passed. Until then the release commit is on a branch of its own and the release is a pre-release nobody is offered.
>
> **The version moves with every release** (pip installs nothing for a number that is not higher), and it moves in
> the release commit only: never bump it on `main` between releases, and never put a release-candidate number
> (`…rc1`) on `main` — an old tool takes it for newer than the release that follows.

1. **Refresh the bundled Mindat snapshot** when it has aged (reviewers with no API key get it):
   `python3 -m pxrd_review.mindat --refresh --bundle`, and commit `pxrd_review/data/`.

2. **The release commit.** Everything to be released is committed. Then, as the LAST commit: the version in both
   `pyproject.toml` and `pxrd_review/__init__.py`, and `CHANGELOG.md`. Run the unit suite and the regression suite
   (`pxrd check "<fixtures>"` — every case must PASS). Do **not** push this commit to `main`.

3. **Start it** — with the notes for reviewers in a file (what changed; no names):
   ```
   python packaging/release.py start --notes notes.md
   ```
   It checks the commit (nothing uncommitted, one version, newer than every release, `main` can be fast-forwarded to
   it), pushes it as the branch `release/<version>` and the tag `v<version>`, and publishes a **pre-release**. Nothing
   is uploaded by hand: the gate (**Actions > Packaged builds**, about five minutes) builds the wheel, runs every
   check, attaches the wheel, the Windows zip and installer and the two macOS disk images with their SHA-256, writes
   the hash-pinned install line at the end of the notes, and has each build — and a command-line install — update
   itself from the release as a reviewer's copy will.

4. **Finish it**, when that run is green:
   ```
   python packaging/release.py finish <version>
   ```
   It reads the run — every job of it, for the commit the tag still names — and the files on the release against
   their published checksums; then it fast-forwards `main` to the release commit and marks the release **Latest**,
   and confirms both. If anything is not as it should be it says what, and moves nothing. A failed gate is not
   repaired in place: fix, and release again under a new version number.

5. **Look at it once**: `pxrd update --check` from an older install must name the new version.

A release candidate (`1.2.3rc1` as the version) goes through the same two commands and the same gate; `finish` checks
it and leaves it a pre-release, with `main` untouched. `PXRD_UPDATE_PRE=1` (or `pxrd update --pre`) makes a copy take it.
If GitHub never gave a job a machine (its Apple-silicon machines are at times short), the run is started again by
itself; by hand: `gh run rerun <id> --failed`. Details of the gate: `packaging/README.md`.
