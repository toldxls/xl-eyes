#!/usr/bin/env python3
"""The upgrade an existing reviewer makes, tried end to end: an OLD release is installed and used, then upgraded to
this checkout — and what the old copy left behind must still be there and still work.

    pip install <an old release's wheel>
    python packaging/upgrade_test.py before WORK        # with the OLD pxrd on PATH: a batch reviewed, the folder remembered
    pip install --upgrade .                             # the upgrade (a directory is always reinstalled)
    python packaging/upgrade_test.py after WORK         # with the NEW pxrd: the version, the memory, the reviewed copies

WORK is a scratch folder — NOT under the system temp folder, where the launcher refuses to remember a batch; the
tool's state goes to WORK/home (PXRD_REVIEW_HOME), never the real one. `after` ends by
running packaging/smoke.py --installed on the upgraded launcher: the same checks a fresh install passes.
"""
import hashlib, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import smoke                                                # the invented entry and paper


def env(work):
    e = {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', 'PXRD_', 'MINDAT'))}
    e.update(PXRD_REVIEW_HOME=os.path.join(work, 'home'), PXRD_NO_UPDATE_CHECK='1', PYTHONUTF8='1')
    return e


def pxrd():
    """The launcher of THIS Python — the one pip just installed into — before any other `pxrd` on PATH."""
    here = os.path.dirname(os.path.abspath(sys.executable))
    for d in (here, os.path.join(here, 'Scripts')):
        for name in ('pxrd.exe', 'pxrd'):
            if os.path.isfile(os.path.join(d, name)):
                return os.path.join(d, name)
    p = shutil.which('pxrd')
    if not p:
        sys.exit('no pxrd beside %s or on PATH' % sys.executable)
    return p


def run(args, work, cwd=None):
    return subprocess.run([pxrd()] + args, stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', errors='replace', env=env(work), cwd=cwd or work, timeout=900)


def installed_version(work):
    r = run(['--version'], work)
    m = re.search(r'pxrd-review (\S+)', r.stdout)
    return m.group(1) if m else None


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def before(work):
    os.makedirs(os.path.join(work, 'home'), exist_ok=True)
    batch = os.path.join(work, 'batch', 'Part 1')
    entry, paper = smoke.make_batch(batch)
    old = installed_version(work)
    r = run(['review', batch], work)
    out = os.path.join(batch, 'review_out')
    made = sorted(os.listdir(out)) if os.path.isdir(out) else []
    state = {'old': old, 'batch': batch, 'entry': sha(entry), 'paper': sha(paper), 'reviewed': made, 'review_rc': r.returncode,
             'copies': {f: sha(os.path.join(out, f)) for f in made if f.endswith('.docx')}}
    # a note the reviewer left beside the copies: nothing of the tool's may take it away
    if os.path.isdir(out):
        with open(os.path.join(out, 'my notes.txt'), 'w', encoding='utf-8') as f:
            f.write('kept by the reviewer\n')
    with open(os.path.join(work, 'state.json'), 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=1)
    print('before: pxrd-review %s reviewed the batch (exit %s): %s' % (old, r.returncode, ', '.join(made) or (r.stderr or r.stdout)[-300:]))
    if not old:
        sys.exit('the old copy does not answer --version')
    if r.returncode != 0 or not any(f.endswith('.docx') for f in made):
        # an old release that can no longer review on today's libraries leaves nothing to upgrade FROM: say so, loudly —
        # a run that then checked nothing passed for the wrong reason. Take that release out of the workflow's list.
        sys.exit('the old copy could not review the batch: this leg proves nothing about an upgrade\n' + (r.stderr or r.stdout)[-600:])
    return 0


def after(work):
    with open(os.path.join(work, 'state.json'), encoding='utf-8') as f:
        st = json.load(f)
    L = smoke.line
    new = installed_version(work)
    L(new == smoke.version(), 'the upgraded copy is this checkout\'s version', '%s -> %s' % (st['old'], new))
    # …and its CODE: the same digest of every module as the checkout (a version number alone says nothing when the
    # release before this one carries the same number)
    m = run(['manifest'], work)
    try:
        code = json.loads(m.stdout).get('code')
    except ValueError:
        code = None
    sys.path.insert(0, ROOT)
    from pxrd_review.exe import source_digest
    L(bool(code) and code == source_digest(os.path.join(ROOT, 'pxrd_review')), 'and this checkout\'s code, module for module', (code or (m.stderr or m.stdout)[-200:])[:16])
    batch = st['batch']; out = os.path.join(batch, 'review_out')
    L((sha(os.path.join(batch, 'I000001(Testite).docx')), sha(os.path.join(batch, 'I000001.pdf'))) == (st['entry'], st['paper']), 'the entry and the paper are as they were')
    kept = [f for f in st['reviewed'] if os.path.exists(os.path.join(out, f))]
    L(kept == st['reviewed'], 'the copies the old version wrote are still there', ', '.join(kept))
    notes = os.path.join(out, 'my notes.txt')
    L(os.path.isfile(notes), 'and so is what the reviewer kept beside them')
    # the folder is remembered: a bare `pxrd review`, typed somewhere else, finds it
    # (the copies the OLD version wrote are dated back first: "reviewed again" is then told by a copy written NOW — the old
    #  copy carries the finding too, and a new version that printed the folder's name and wrote nothing passed this line)
    long_ago = 946684800                                    # 2000-01-01
    copies = [f for f in st['reviewed'] if f.endswith('.docx') and os.path.exists(os.path.join(out, f))]
    for f in copies:
        os.utime(os.path.join(out, f), (long_ago, long_ago))
    r = run(['review'], work, cwd=os.path.join(work, 'home'))
    L(r.returncode == 0 and os.path.basename(batch) in (r.stdout + r.stderr), 'the remembered folder is reopened by the new version',
      (r.stderr or r.stdout)[-300:] if r.returncode else '')
    got = smoke.commented(batch)
    rewritten = [f for f in copies if os.path.getmtime(os.path.join(out, f)) > long_ago + 86400]
    L(bool(copies) and rewritten == copies and bool(got) and all(n > 0 for _, n in got),
      'and reviewed again by it: the copy was written anew and carries the finding (9.12 against the paper\'s 9.123)',
      '%s; written anew: %s of %s' % (', '.join('%s (%d)' % g for g in got), len(rewritten), len(copies)))
    L(os.path.isfile(notes), 'the reviewer\'s file survived the rerun')
    # the state the old copy wrote is read by the new one from the same place
    L(os.path.isfile(os.path.join(work, 'home', '.cache', 'pxrd_last.json')), 'the launcher memory is where the old version left it')
    bad = smoke.RESULTS.count(False)
    print('%d upgrade checks, %s' % (len(smoke.RESULTS), 'all passed' if not bad else '%d FAILED' % bad), flush=True)
    r = subprocess.run([sys.executable, os.path.join(HERE, 'smoke.py'), '--installed', pxrd()], cwd=work)
    return 1 if bad or r.returncode else 0


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in ('before', 'after'):
        sys.exit(__doc__)
    work = os.path.abspath(sys.argv[2]); os.makedirs(work, exist_ok=True)
    sys.exit(before(work) if sys.argv[1] == 'before' else after(work))
