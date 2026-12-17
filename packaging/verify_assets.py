#!/usr/bin/env python3
"""The packaged builds a release is about to receive, checked as a set (the workflow's last step before attaching):

    python packaging/verify_assets.py DIR [VERSION]

DIR holds what the build legs uploaded. Exactly the four expected files for VERSION (default: this checkout's) must be
there, each must match the SHA-256 its own leg recorded, and nothing else may be. Writes DIR/SHA256SUMS-packaged.txt
(the four lines) and removes the per-leg files. Exit 0 only when the set is whole.
"""
import hashlib, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv):
    if not argv or not os.path.isdir(argv[0]):
        sys.exit(__doc__)
    d = argv[0]
    if len(argv) > 1:
        v = argv[1].lstrip('vV')
    else:
        with open(os.path.join(os.path.dirname(HERE), 'pxrd_review', '__init__.py'), encoding='utf-8') as f:
            v = re.search(r'__version__\s*=\s*["\']([^"\']+)', f.read()).group(1)
    want = ['xl-eyes-%s-macos-arm64.dmg' % v, 'xl-eyes-%s-macos-x86_64.dmg' % v, 'xl-eyes-%s-windows-x64-setup.exe' % v, 'xl-eyes-%s-windows-x64.zip' % v]
    names = sorted(os.listdir(d))
    legs = [n for n in names if re.fullmatch(r'SHA256SUMS-(windows-x64|macos-arm64|macos-x86_64)\.txt', n)]
    problems = []
    extra = [n for n in names if n not in want and n not in legs and n != 'SHA256SUMS-packaged.txt']
    problems += ['not expected here: %s' % n for n in extra]
    problems += ['missing: %s' % n for n in want if n not in names]
    recorded = {}
    for leg in legs:
        with open(os.path.join(d, leg), encoding='utf-8') as f:
            for ln in f:
                m = re.fullmatch(r'([0-9a-f]{64})  (\S+)\s*', ln)
                if not m:
                    problems.append('%s: a line that is no checksum: %r' % (leg, ln.strip()[:60])); continue
                if m.group(2) in recorded:
                    problems.append('%s is listed by two legs' % m.group(2))
                recorded[m.group(2)] = m.group(1)
    if len(legs) != 3:
        problems.append('%d of 3 per-leg checksum files' % len(legs))
    for n in want:
        p = os.path.join(d, n)
        if not os.path.isfile(p):
            continue
        if os.path.getsize(p) < 5_000_000:
            problems.append('%s is only %d bytes' % (n, os.path.getsize(p)))
        h = hashlib.sha256()
        with open(p, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                h.update(chunk)
        if recorded.get(n) != h.hexdigest():
            problems.append('%s: its bytes are %s…, its leg recorded %s' % (n, h.hexdigest()[:16], (recorded.get(n) or 'nothing')[:16]))
    problems += ['a checksum for %s, which is not one of the four' % n for n in recorded if n not in want]
    for pr in problems:
        print('PROBLEM: ' + pr)
    if problems:
        return 1
    with open(os.path.join(d, 'SHA256SUMS-packaged.txt'), 'w', encoding='utf-8', newline='\n') as f:
        for n in want:
            f.write('%s  %s\n' % (recorded[n], n))
    for leg in legs:
        os.remove(os.path.join(d, leg))
    for n in want:
        print('%s  %s  (%.1f MB)' % (recorded[n], n, os.path.getsize(os.path.join(d, n)) / 1e6))
    print('the four packaged builds of %s are whole' % v)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
