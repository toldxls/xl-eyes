#!/usr/bin/env python3
"""The upgrade an existing reviewer makes, tried end to end: an OLD release is installed and used, then upgraded to
this checkout — and what the old copy left behind must still be there and still work.

    pip install <an old release's wheel>
    python packaging/upgrade_test.py before WORK        # with the OLD pxrd on PATH: a batch reviewed, the folder remembered
    pip install --upgrade .                             # the upgrade (a directory is always reinstalled)
    python packaging/upgrade_test.py after WORK         # with the NEW pxrd: the version, the memory, the reviewed copies

WORK is a scratch folder; the tool's state goes to WORK/home (PXRD_REVIEW_HOME), never the real one. `after` ends by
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
    p = shutil.which('pxrd')
    if not p:
        sys.exit('no pxrd on PATH')
    return p


def run(args, work, cwd=None):
    return subprocess.run([pxrd()] + args, capture_output=True, encoding='utf-8', errors='replace', env=env(work), cwd=cwd or work, timeout=900)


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
    state = {'old': old, 'batch': batch, 'entry': sha(entry), 'paper': sha(paper), 'reviewed': made, 'review_rc': r.returncode}
    # a note the reviewer left beside the copies: nothing of the tool's may take it away
    if os.path.isdir(out):
        with open(os.path.join(out, 'my notes.txt'), 'w', encoding='utf-8') as f:
            f.write('kept by the reviewer\n')
    with open(os.path.join(work, 'state.json'), 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=1)
    print('before: pxrd-review %s reviewed the batch (exit %s): %s' % (old, r.returncode, ', '.join(made) or (r.stderr or r.stdout)[-300:]))
    if not old:
        sys.exit('the old copy does not answer --version')
    return 0


def after(work):
    with open(os.path.join(work, 'state.json'), encoding='utf-8') as f:
        st = json.load(f)
    L = smoke.line
    new = installed_version(work)
    L(new == smoke.version(), 'the upgraded copy is this checkout\'s version', '%s -> %s' % (st['old'], new))
    batch = st['batch']; out = os.path.join(batch, 'review_out')
    L((sha(os.path.join(batch, 'I000001(Testite).docx')), sha(os.path.join(batch, 'I000001.pdf'))) == (st['entry'], st['paper']), 'the entry and the paper are as they were')
    if st['review_rc'] == 0:
        kept = [f for f in st['reviewed'] if os.path.exists(os.path.join(out, f))]
        L(kept == st['reviewed'], 'the copies the old version wrote are still there', ', '.join(kept))
        notes = os.path.join(out, 'my notes.txt')
        L(os.path.isfile(notes), 'and so is what the reviewer kept beside them')
        # the folder is remembered: a bare `pxrd review`, typed somewhere else, finds it
        r = run(['review'], work, cwd=os.path.join(work, 'home'))
        L(r.returncode == 0 and os.path.basename(batch) in (r.stdout + r.stderr), 'the remembered folder is reopened by the new version',
          (r.stderr or r.stdout)[-300:] if r.returncode else '')
        got = smoke.commented(batch)
        L(bool(got) and all(n > 0 for _, n in got), 'and reviewed again: the copy carries its comments', ', '.join('%s (%d)' % g for g in got))
        L(os.path.isfile(notes), 'the reviewer\'s file survived the rerun')
    else:
        print('      (the old version could not review on this machine: only the upgrade itself is checked)')
    bad = smoke.RESULTS.count(False)
    print('%d upgrade checks, %s' % (len(smoke.RESULTS), 'all passed' if not bad else '%d FAILED' % bad), flush=True)
    r = subprocess.run([sys.executable, os.path.join(HERE, 'smoke.py'), '--installed', pxrd()], cwd=work)
    return 1 if bad or r.returncode else 0


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in ('before', 'after'):
        sys.exit(__doc__)
    work = os.path.abspath(sys.argv[2]); os.makedirs(work, exist_ok=True)
    sys.exit(before(work) if sys.argv[1] == 'before' else after(work))
