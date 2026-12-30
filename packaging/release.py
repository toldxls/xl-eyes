#!/usr/bin/env python3
"""A release, in two commands — and `main` moves only at the second.

    python packaging/release.py start  [--notes FILE]      on the release commit: the version bumped, committed
    python packaging/release.py finish <version>           when the gate has passed

`start` checks the commit (clean tree, one version in both files, newer than everything published, `main` can be
fast-forwarded to it), pushes it as the branch `release/<version>` and as the tag `v<version>` — NOT to `main` — and
publishes the release as a PRE-RELEASE, which no installed tool is offered. That starts the gate
(.github/workflows/packaged-builds.yml): the wheel is built there, every check runs, the wheel and the packaged builds
are attached, each build updates itself from the release.

`finish` refuses unless that gate passed, whole, for the commit the tag still names, and the files on the release are
the ones the gate made. Then, for a final version, back to back: `main` is fast-forwarded to the release commit and
the release is marked Latest. That is the one moment a release reaches anybody — a tool of 0.22.1 or older follows
`main` by its version number, every later tool and every packaged build follows the release marked Latest — and it
comes after every check, never before. A release candidate (1.2.3rc1) is checked the same way and left as it is:
a pre-release, `main` untouched.

Also, for the workflows:   release.py older <tag> <wheel | macos-arm64.dmg | …>      release.py newest
"""
import argparse, hashlib, json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from pxrd_review.update import REPO, vkey                    # noqa: E402

FIRST_SELF_UPDATING = '0.23.0rc5'       # the first build that updates itself AND can send a token with its question
BUILDS = ('-macos-arm64.dmg', '-macos-x86_64.dmg', '-windows-x64-setup.exe', '-windows-x64.zip')
# What a release's files are CALLED on its page (GitHub shows this beside the download, in place of the file name):
# a reviewer picks by system, and is told which files are not for picking. By the end of the file's name.
LABELS = (('-windows-x64-setup.exe', 'Windows — installer (recommended)'),
          ('-windows-x64.zip', 'Windows — zip, no installation'),
          ('-macos-arm64.dmg', 'Mac — Apple silicon (M1 and later)'),
          ('-macos-x86_64.dmg', 'Mac — Intel'),
          ('.whl', 'Not a download for the app: the Python package, for the command-line install (pip)'),
          ('SHA256SUMS.txt', 'Not a download: checksums, read by the tool\'s own updater'))
LICENCE = ('The packaged builds contain PyMuPDF and MuPDF and are distributed under the AGPL-3.0; THIRD-PARTY.txt inside '
           'each names every component and where its source is.')

# What the gate's run must show, by job name: (pattern, how many jobs). A changed matrix changes a number here —
# until it does, `finish` refuses, which is the safe way round.
# (On Apple silicon the pinned unit suite and the command-line install are steps of the `macos-arm64` build job.)
REQUIRED = ((r'windows-x64', 1), (r'macos-arm64', 1), (r'macos-x86_64', 1), (r'unit suite, pinned libraries \(.*\)', 2),
            (r'command line \(.*\)', 6), (r'upgrade from .*', 4), (r'unit suite \(ci\.yml\) / .*', 3), (r'the wheel', 1),
            (r'held as a pre-release', 1), (r'attach', 1), (r'self-update / .*', 4), (r'every check passed', 1))
MAY_SKIP = (r'the packaged files, as a set \(a rehearsal\)', r'the newest release with builds', r'self-update-rehearsal.*')


class Stop(Exception):
    """The release does not go on, for this reason."""


def label_for(name):
    """The display name of a release file — every file a release carries has one."""
    for end, label in LABELS:
        if name.endswith(end):
            return label
    raise Stop('%s is not a file of a release: no label for it' % name)


def download_table(version):
    """The top of a release's notes: which file for which computer, as four links — the list of files below it on the
    page cannot be ordered or grouped, and begins with the files that are not downloads at all."""
    d = 'https://github.com/%s/releases/download/v%s/xl-eyes-%s' % (REPO, version, version)
    return ('## Download\n\n'
            '| Your computer | Download |\n|---|---|\n'
            '| **Windows** | **[Installer](%s-windows-x64-setup.exe)** (recommended) · or [a zip, nothing installed](%s-windows-x64.zip) |\n'
            '| **Mac** with Apple silicon (M1 and later) | **[Disk image](%s-macos-arm64.dmg)** |\n'
            '| **Mac** with an Intel processor | **[Disk image](%s-macos-x86_64.dmg)** |\n\n'
            'Open it and the review window opens — there is nothing else to install. *Which Mac?* Apple menu → About This Mac.\n\n'
            'The first launch asks once, because the app is not signed with a paid certificate: on Windows, **More info → Run anyway**; '
            'on a Mac, **Done**, then System Settings → Privacy & Security → **Open Anyway**.\n\n'
            'Already using xl-eyes? Nothing to download: the version chip at the top right of the window offers the update.\n\n'
            '*The other files under "Assets" below are used by the tool itself — its updater and the command-line install — and are '
            'not downloads to pick from.*\n\n---\n\n' % (d, d, d, d))


def is_final(v):
    return bool(re.fullmatch(r'\d+\.\d+\.\d+', v.lstrip('vV')))


def wheel_name(v):
    return 'pxrd_review-%s-py3-none-any.whl' % v


# ------------------------------------------------------------------ what a list of releases says (pure)
def gated(rel):
    """Did this release pass its gate? A release candidate is judged by its files alone (it stays a pre-release for
    good). A FINAL version that is still a pre-release is one whose gate failed or has not ended: its builds are not
    ones to update from — a broken updater there would fail every later release's check of the update."""
    v = (rel.get('tag_name') or '').lstrip('vV')
    return not rel.get('draft') and not (is_final(v) and rel.get('prerelease'))


def older(releases, tag, suffix):
    """(tag, asset name) of the newest release BELOW `tag` that carries the file for `suffix` ('wheel', or the end of a
    build's name: 'macos-arm64.dmg') from a build that can update itself and passed its gate — or None."""
    if suffix != 'wheel':
        suffix = '-' + suffix.lstrip('-')                  # given without its dash on a command line (an argument that begins with one is an option)
    best = None
    for r in releases:
        t = r.get('tag_name') or ''
        v = t.lstrip('vV')
        name = wheel_name(v) if suffix == 'wheel' else 'xl-eyes-%s%s' % (v, suffix)
        if not gated(r) or not (vkey(FIRST_SELF_UPDATING) <= vkey(t) < vkey(tag)):
            continue
        if name not in [a.get('name') for a in r.get('assets') or []]:
            continue
        if best is None or vkey(t) > vkey(best[0]):
            best = (t, name)
    return best


def newest(releases):
    """The newest release that carries all four builds and passed its gate (what a branch rehearses against)."""
    have = [r['tag_name'] for r in releases if gated(r) and vkey(r.get('tag_name') or '') >= vkey(FIRST_SELF_UPDATING)
            and all('xl-eyes-%s%s' % (r['tag_name'].lstrip('vV'), s) in [a.get('name') for a in r.get('assets') or []] for s in BUILDS)]
    return max(have, key=vkey) if have else None


def judge_run(run, jobs, sha):
    """Why this run of the gate does NOT clear the release — [] when it does."""
    why = []
    if not run:
        return ['no run of the gate was found for this release']
    if run.get('head_sha') != sha:
        why.append('the gate ran on %s, the tag names %s' % (str(run.get('head_sha'))[:10], sha[:10]))
    if run.get('status') != 'completed':
        why.append('the gate has not finished (%s)' % run.get('status'))
    elif run.get('conclusion') != 'success':
        why.append('the gate ended %s' % run.get('conclusion'))
    names = [j.get('name') or '' for j in jobs]
    for pattern, count in REQUIRED:
        hits = [j for j in jobs if re.fullmatch(pattern, j.get('name') or '')]
        if len(hits) != count:
            why.append('%d job(s) named like %r, %d expected' % (len(hits), pattern, count))
        why += ['%s: %s' % (j['name'], j.get('conclusion') or j.get('status')) for j in hits if j.get('conclusion') != 'success']
    for j in jobs:
        n = j.get('name') or ''
        if any(re.fullmatch(p, n) for p, _ in REQUIRED):
            continue
        if j.get('conclusion') == 'skipped' and any(re.fullmatch(p, n) for p in MAY_SKIP):
            continue
        if j.get('conclusion') != 'success':
            why.append('%s: %s' % (n, j.get('conclusion') or j.get('status')))
    return why


def judge_release(rel, version, sums, digests):
    """Why the release's FILES are not what a gate leaves — [] when they are. `sums`: the text of the one checksum file
    (it lists the wheel and the four builds); `digests`: {asset name: sha256 hex} as GitHub (or a download) gives them."""
    why = []
    want = [wheel_name(version), 'SHA256SUMS.txt'] + ['xl-eyes-%s%s' % (version, s) for s in BUILDS]
    have = sorted(a.get('name') for a in rel.get('assets') or [])
    why += ['missing from the release: %s' % n for n in want if n not in have]
    why += ['on the release and not the gate\'s: %s' % n for n in have if n not in want]
    listed = {}
    for m in re.finditer(r'(?m)^([0-9a-f]{64})\s+\*?(\S+)\s*$', sums or ''):
        listed[m.group(2)] = m.group(1)
    shown = {a.get('name'): a.get('label') or '' for a in rel.get('assets') or []}
    why += ['%s is shown on the page as %r, not as %r' % (n, shown[n] or n, label_for(n)) for n in want if n in shown and shown[n] != label_for(n)]
    for n in want:
        if n.startswith('SHA256SUMS'):
            continue
        if n not in listed:
            why.append('no published SHA-256 for %s' % n)
        elif n in have and digests.get(n) != listed[n]:
            why.append('%s: its bytes are %s…, the checksum file says %s…' % (n, str(digests.get(n))[:12], listed[n][:12]))
    return why


# ------------------------------------------------------------------ the outside world
def sh(*cmd, check=True, cwd=ROOT):
    r = subprocess.run(list(cmd), capture_output=True, text=True, cwd=cwd)
    if check and r.returncode != 0:
        raise Stop('%s\n%s' % (' '.join(cmd), (r.stderr or r.stdout).strip()[-600:]))
    return r.stdout.strip() if check else r


def api(path):
    return json.loads(sh('gh', 'api', 'repos/%s/%s' % (REPO, path)))


def releases():
    return api('releases?per_page=100')


def code_version():
    with open(os.path.join(ROOT, 'pxrd_review', '__init__.py'), encoding='utf-8') as f:
        a = re.search(r'__version__\s*=\s*["\']([^"\']+)', f.read()).group(1)
    with open(os.path.join(ROOT, 'pyproject.toml'), encoding='utf-8') as f:
        b = re.search(r'(?m)^version\s*=\s*["\']([^"\']+)', f.read()).group(1)
    if a != b:
        raise Stop('pxrd_review/__init__.py says %s, pyproject.toml %s' % (a, b))
    return a


def check_start(version, dirty, published, main_is_behind, tag_exists):
    """Why this commit is not one to release — [] when it is. (The facts are passed in: the function is the rule.)"""
    why = []
    if dirty:
        why.append('the working tree has changes that are not committed:\n    ' + '\n    '.join(dirty[:8]))
    if not re.fullmatch(r'\d+\.\d+\.\d+((a|b|rc)\d+)?', version):
        why.append('%s is not a version this process releases (1.2.3 or 1.2.3rc1)' % version)
    if tag_exists:
        why.append('the tag v%s exists already: a release is never made twice — bump the version' % version)
    # against every release that IS one (not a draft, not a pre-release): a candidate may sit above or below
    stale = [r['tag_name'] for r in published if not r.get('draft') and not r.get('prerelease') and vkey(r['tag_name']) >= vkey(version)]
    if stale:
        why.append('%s is not newer than: %s (pip installs nothing for a number that is not higher)' % (version, ', '.join(sorted(stale, key=vkey)[-3:])))
    if not main_is_behind:
        why.append('origin/main is not an ancestor of this commit: main could not be fast-forwarded to the release — merge main in first')
    return why


def default_notes(version):
    if is_final(version):
        raise Stop('a release needs its notes: --notes FILE (what changed, for reviewers; no names)')
    return ('A release candidate. **Not for review work** — use the release marked Latest. A pre-release is never offered to an '
            'installed copy.\n\nThe workflow checks it as it checks every release: the wheel is built and tested, the upgrade from older '
            'releases is tried, the packaged builds — a Windows zip and installer, macOS disk images for Apple silicon and Intel — are '
            'built, tested and attached, and each then updates itself from this page. Until that run has finished, this page carries no files.')


def cmd_start(a):
    version = code_version()
    sh('git', 'fetch', 'origin', '--tags', '--prune')
    dirty = [ln for ln in sh('git', 'status', '--porcelain').splitlines() if ln.strip()]
    sha = sh('git', 'rev-parse', 'HEAD')
    behind = sh('git', 'merge-base', '--is-ancestor', 'origin/main', 'HEAD', check=False).returncode == 0
    tagged = bool(sh('git', 'ls-remote', '--tags', 'origin', 'refs/tags/v%s' % version)) or sh('git', 'rev-parse', '-q', '--verify', 'refs/tags/v%s' % version, check=False).returncode == 0
    why = check_start(version, dirty, releases(), behind, tagged)
    if why:
        raise Stop('not released:\n  - ' + '\n  - '.join(why))
    if a.notes:
        with open(a.notes, encoding='utf-8') as f:
            notes = f.read().strip()
    else:
        notes = default_notes(version)
    notes = download_table(version) + notes
    notes += '\n\n' + LICENCE + '\n'              # (the first-launch question is in the table that opens the notes)
    title = a.title or ('v%s — release candidate (not for review work)' % version if not is_final(version) else 'v%s' % version)
    print('releasing %s from %s' % (version, sha[:10]))
    if a.dry_run:
        print('(dry run: nothing pushed, nothing published)\n--- title: %s\n--- notes:\n%s' % (title, notes))
        return 0
    sh('git', 'push', 'origin', '%s:refs/heads/release/%s' % (sha, version))
    sh('git', 'tag', '-a', 'v%s' % version, '-m', 'v%s' % version, sha)
    sh('git', 'push', 'origin', 'refs/tags/v%s' % version)              # this ONE tag, by name
    with tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8') as f:
        f.write(notes)
    try:
        url = sh('gh', 'release', 'create', 'v%s' % version, '--repo', REPO, '--prerelease', '--verify-tag', '--title', title, '--notes-file', f.name)
    finally:
        os.unlink(f.name)
    print('published as a pre-release: %s\nthe gate is running (about five minutes):  gh run watch --repo %s\nthen:  python packaging/release.py finish %s' % (url, REPO, version))
    return 0


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def gate_state(version):
    """Everything `finish` decides on, read from GitHub: (release, tag commit, run, jobs, problems)."""
    tag = 'v%s' % version
    rel = api('releases/tags/%s' % tag)
    sha = api('commits/%s' % tag)['sha']
    runs = [r for r in api('actions/runs?event=release&head_sha=%s&per_page=50' % sha).get('workflow_runs', []) if r.get('name') == 'Packaged builds']
    run = max(runs, key=lambda r: r.get('run_number', 0)) if runs else None
    jobs = api('actions/runs/%s/jobs?per_page=100&filter=latest' % run['id']).get('jobs', []) if run else []
    why = judge_run(run, jobs, sha)
    with tempfile.TemporaryDirectory() as d:
        digests, texts = {}, {}
        for a in rel.get('assets') or []:
            n = a.get('name')
            if str(a.get('digest') or '').startswith('sha256:'):
                digests[n] = a['digest'].split(':', 1)[1]
            if n.startswith('SHA256SUMS') or (n.endswith('.whl') and n not in digests):
                sh('gh', 'release', 'download', tag, '--repo', REPO, '-p', n, '-D', d, '--clobber')
                if n.startswith('SHA256SUMS'):
                    with open(os.path.join(d, n), encoding='utf-8') as f:
                        texts[n] = f.read()
                else:
                    digests[n] = _sha256(os.path.join(d, n))
        why += judge_release(rel, version, texts.get('SHA256SUMS.txt'), digests)
    return rel, sha, run, jobs, why


def cmd_finish(a):
    version = a.version.lstrip('vV')
    tag = 'v%s' % version
    sh('git', 'fetch', 'origin', '--tags', '--prune')
    rel, sha, run, jobs, why = gate_state(version)
    local = sh('git', 'rev-parse', '-q', '--verify', '%s^{commit}' % tag, check=False)
    if local.returncode == 0 and local.stdout.strip() != sha:
        why.append('the tag here names %s, on GitHub %s' % (local.stdout.strip()[:10], sha[:10]))
    if not rel.get('prerelease'):
        why.append('the release is not a pre-release any more: it was marked by hand, or finished already')
    if sh('git', 'merge-base', '--is-ancestor', 'origin/main', sha, check=False).returncode != 0:
        why.append('origin/main has moved and is no longer an ancestor of the release commit')
    latest = api('releases/latest').get('tag_name')
    if is_final(version) and latest and vkey(latest) >= vkey(version):
        why.append('the latest release is %s: %s would move it backwards' % (latest, tag))
    if why:
        raise Stop('%s is NOT finished — nothing was moved or marked:\n  - ' % tag + '\n  - '.join(why))
    print('%s: the gate passed (%d jobs, run %s) for %s, and the release carries its six files with the checksums published for them' % (tag, len(jobs), run['id'], sha[:10]))
    if not is_final(version):
        print('a release candidate: left a pre-release, main not moved.')
        return 0
    if a.dry_run:
        print('(dry run) would now: git push origin %s:refs/heads/main ; gh release edit %s --prerelease=false --latest' % (sha[:10], tag))
        return 0
    sh('git', 'push', 'origin', '%s:refs/heads/main' % sha)              # fast-forward only: no force, ever
    sh('gh', 'release', 'edit', tag, '--repo', REPO, '--prerelease=false', '--latest')
    now_latest, now_main = api('releases/latest').get('tag_name'), api('commits/main')['sha']
    if now_latest != tag or now_main != sha:
        raise Stop('after the two steps GitHub names %s as latest and main is %s — look at once' % (now_latest, now_main[:10]))
    print('%s is the latest release and main is at %s: every install is offered it now.' % (tag, sha[:10]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('start'); s.add_argument('--notes'); s.add_argument('--title'); s.add_argument('--dry-run', action='store_true')
    f = sub.add_parser('finish'); f.add_argument('version'); f.add_argument('--dry-run', action='store_true')
    o = sub.add_parser('older'); o.add_argument('tag'); o.add_argument('suffix')
    lb = sub.add_parser('label'); lb.add_argument('name')
    sub.add_parser('newest')
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'start':
            return cmd_start(a)
        if a.cmd == 'finish':
            return cmd_finish(a)
        if a.cmd == 'label':
            sys.stdout.write(label_for(os.path.basename(a.name)) + '\n')
            return 0
        if a.cmd == 'older':
            got = older(releases(), a.tag, a.suffix)
            sys.stdout.write((' '.join(got) if got else '') + '\n')
            return 0
        got = newest(releases())
        sys.stdout.write((got or '') + '\n')
        return 0
    except Stop as ex:
        print(str(ex), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
