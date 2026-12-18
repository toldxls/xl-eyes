#!/usr/bin/env python3
"""Write packaging/requirements-build.txt: every package a packaged build is made from, at ONE version, with the
SHA-256 of each wheel PyPI publishes for it (Windows x64, macOS, pure-Python; CPython 3.15).

    python packaging/pin.py            # rewrite the file from PINS below (asks pypi.org for the hashes)
    python packaging/pin.py --check    # the file IS what PINS says, and pyproject.toml's dependencies are all in it (no network)
    python packaging/pin.py --verify   # …and every hash in it is one PyPI publishes for that version (network)
    python packaging/pin.py --outdated # which pins have a newer release upstream (network; exit 0 — it informs)

The build installs with `pip install --require-hashes --only-binary :all: -r packaging/requirements-build.txt`, so
what is frozen into a reviewer's copy is exactly these files: a new release of a library, or a wheel replaced upstream,
cannot slip in, and pip itself refuses a dependency that is not listed here. To move a version, edit PINS, run this,
build, and run packaging/smoke.py and the unit suite on it.

Why these versions. PyMuPDF is the library every READING goes through, so both forms stay on ONE line of it, 1.x:
the builds pin the newest 1.x and pyproject.toml holds pip below 2. On a fresh install with Python 3.10 or later that
is the very same version; not everywhere — Python 3.9 gets the last 1.x built for it (1.26), a macOS older than 10.15
gets 1.27, and a copy installed earlier keeps the 1.x it has (pip upgrades a library only when it must). `pxrd
selftest` and `pxrd manifest` say which one a copy runs on. The cost of the line: 1.x has had no release since 2.0
appeared, so MuPDF fixes will stop reaching it — moving to 2.x is the way to get them. Not 2.x, for reasons that are about reach, not about reading (measured on
all 1,835 corpus papers, 2.2 reads 13 % of them with other spacing and no reader does worse):
  - 2.x publishes no wheel for Intel Macs, 32-bit or ARM Windows, or Python below 3.11 — there could be no Intel
    macOS build, and pip quietly gives those machines an older PyMuPDF than everyone else;
  - 2.x depends on a layout-model stack (onnxruntime, numpy, networkx: ~250 MB) the tool never loads.
Moving to 2.x is a decision to drop those machines; make it here and in pyproject.toml together (`--check` holds the
two in step). The web stack and the certificate bundle are current as of the pin.
"""
import json, os, re, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'requirements-build.txt')
WIN, MAC = "sys_platform == 'win32'", "sys_platform == 'darwin'"
PINS = [
    # --- what a reading depends on
    ('PyMuPDF', '1.28.2', None),
    ('python-docx', '1.2.0', None),
    ('lxml', '6.2.1', None),
    ('openpyxl', '3.1.5', None),
    ('et_xmlfile', '2.0.0', None),
    ('typing_extensions', '4.16.0', None),
    # --- the review window (localhost only) and HTTPS to Mindat / GitHub
    ('Flask', '3.1.3', None),
    ('Werkzeug', '3.1.9', None),
    ('Jinja2', '3.1.6', None),
    ('MarkupSafe', '3.0.4', None),
    ('itsdangerous', '2.2.0', None),
    ('click', '8.5.1', None),
    ('blinker', '1.9.0', None),
    ('certifi', '2026.11.20', None),
    # --- the freezer (build time only; none of it is packed except the bootloader)
    ('pyinstaller', '6.22.3', None),
    ('pyinstaller-hooks-contrib', '2026.11', None),
    ('altgraph', '0.17.5', None),
    ('packaging', '26.4', None),
    ('setuptools', '84.2.1', None),
    ('macholib', '1.16.4', MAC),
    ('pefile', '2024.8.26', WIN),
    ('pywin32-ctypes', '0.2.3', WIN),
]
FROZEN = (3, 15)                              # the Python a build freezes: the workflow's `python-version` is this line's (tests.test_workflows)
CP = 'cp%d%d' % FROZEN
PY_OK = re.compile(r'^(py3|py2\.py3|cp3(\d+))$')


def wheel_ok(filename):
    """A wheel CPython 3.15 can install on Windows x64 or macOS."""
    m = re.match(r'^.+?-[^-]+?(?:-\d[^-]*)?-([^-]+)-([^-]+)-([^-]+)\.whl$', filename)
    if not m:
        return False
    py, abi, plat = m.groups()
    ok_py = False
    for tag in py.split('.'):
        g = PY_OK.match(tag)
        if g and (tag in ('py3', CP) or (g.group(2) and abi == 'abi3' and int(g.group(2)) <= FROZEN[1])):
            ok_py = True
    if py == 'py2.py3':
        ok_py = True
    return ok_py and (plat == 'any' or 'win_amd64' in plat or 'macosx' in plat)


def _ssl_context():
    """python.org's macOS builds ship without CA certificates: certifi's bundle when it is there. Verification is never
    turned off — these hashes are what the build trusts."""
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def fetch(name, version):
    url = 'https://pypi.org/pypi/%s/json' % name if version is None else 'https://pypi.org/pypi/%s/%s/json' % (name, version)
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'pin.py'}), timeout=30, context=_ssl_context()) as r:
        return json.load(r)


def main():
    if '--outdated' in sys.argv:
        behind = []
        for name, version, _ in PINS:
            latest = fetch(name, None)['info']['version']
            if latest != version:
                behind.append('%s %s (latest %s)' % (name, version, latest))
        for b_ in behind:
            print('::warning title=pin behind upstream::%s' % b_ if os.environ.get('GITHUB_ACTIONS') else 'behind: %s' % b_)
        print('%d of %d pins are the latest release' % (len(PINS) - len(behind), len(PINS)))
        return 0
    if '--check' in sys.argv or '--verify' in sys.argv:
        with open(OUT, encoding='utf-8') as f:
            text = f.read()
        norm = lambda n: re.sub(r'[-_.]+', '-', n).lower()
        problems = []
        # the file is PINS and nothing else: every requirement line parsed, not only those that look right
        have = {}
        for ln in text.splitlines():
            ln = ln.strip()
            if not ln or ln.startswith('#') or ln.startswith('--hash='):
                continue
            m = re.match(r'^([A-Za-z0-9_.-]+)==([^\s;\\]+)', ln)
            if not m:
                problems.append('a line that is no pinned requirement: %r' % ln[:60]); continue
            if norm(m.group(1)) in have:
                problems.append('%s is listed twice' % m.group(1))
            have[norm(m.group(1))] = m.group(2)
        want = {norm(n): v for n, v, _ in PINS}
        problems += ['%s: PINS says %s, the file says %s' % (n, v, have.get(n)) for n, v in want.items() if have.get(n) != v]
        problems += ['%s==%s is in the file and not in PINS' % (n, v) for n, v in have.items() if n not in want]
        # pyproject.toml: read as TOML (a line can hold two requirements, a requirement can carry an extra or a marker)
        try:
            import tomllib
            with open(os.path.join(os.path.dirname(HERE), 'pyproject.toml'), 'rb') as f:
                deps = tomllib.load(f)['project']['dependencies']
        except ImportError:
            deps = None
            print('pyproject.toml: not read (tomllib needs Python 3.11) — the dependency checks are skipped')
        if deps is not None:
            if not deps:
                problems.append('pyproject.toml names no dependencies')
            for dep in deps:
                m = re.match(r'^\s*([A-Za-z0-9_.-]+)\s*(\[[^\]]*\])?\s*([^;]*)', dep)
                name, extra, spec = m.group(1), m.group(2), m.group(3).strip()
                if extra:
                    problems.append('%s: an extra %s brings dependencies this file cannot see — pin them by name' % (name, extra))
                if norm(name) not in want:
                    problems.append('%s is a dependency of pyproject.toml and is NOT pinned for the packaged build' % name); continue
                try:
                    from packaging.specifiers import SpecifierSet
                    if spec and not SpecifierSet(spec).contains(want[norm(name)], prereleases=True):
                        problems.append('%s: pinned %s, which pyproject.toml (%s) does not allow' % (name, want[norm(name)], spec))
                except ImportError:
                    pass
            # PyMuPDF is ONE line of versions in both forms: pip must be held below the next major line
            spec = next((re.sub(r'^\s*PyMuPDF\s*', '', d, flags=re.I).split(';')[0] for d in deps if re.match(r'\s*PyMuPDF\b', d, re.I)), '')
            upper = re.search(r'<\s*(\d+)', spec)
            pin = want.get('pymupdf', '')
            if not (upper and pin.split('.')[0].isdigit() and int(upper.group(1)) == int(pin.split('.')[0]) + 1):
                problems.append('PyMuPDF: pinned %s but pyproject.toml allows %r — the cap must be the next major line' % (pin, spec))
            print('pyproject.toml: %d dependencies checked against the pins' % len(deps))
        if '--verify' in sys.argv:
            # every hash in the file is one PyPI publishes for that version, and none is missing
            blocks = re.findall(r'(?m)^([A-Za-z0-9_.-]+)==([^\s;\\]+)[^\n]*\n((?:\s+--hash=sha256:[0-9a-f]{64}[ \\]*\n?)+)', text)
            for name, version, hashes in blocks:
                got = set(re.findall(r'sha256:([0-9a-f]{64})', hashes))
                real = {u['digests']['sha256'] for u in fetch(name, version)['urls'] if u['packagetype'] == 'bdist_wheel' and wheel_ok(u['filename']) and not u.get('yanked')}
                if got != real:
                    problems.append('%s==%s: the hashes are not the ones PyPI publishes (%d extra, %d missing)' % (name, version, len(got - real), len(real - got)))
            if len(blocks) != len(have):
                problems.append('%d of %d requirements carry no hash' % (len(have) - len(blocks), len(have)))
            print('hashes compared with PyPI for %d packages' % len(blocks))
        for pr in problems:
            print('PROBLEM: ' + pr)
        print('requirements-build.txt %s' % ('is OUT OF STEP' if problems else 'is PINS, exactly (%d packages)' % len(have)))
        return 1 if problems else 0
    lines = ['# Written by packaging/pin.py — do not edit by hand. Every package of a packaged build, one version each,',
             '# with the SHA-256 of each wheel PyPI publishes for it (Windows x64, macOS, pure Python; CPython 3.15).',
             '#   pip install --require-hashes --only-binary :all: -r packaging/requirements-build.txt', '']
    for name, version, marker in PINS:
        j = fetch(name, version)
        version = version or j['info']['version']
        files = [u for u in j['urls'] if u['packagetype'] == 'bdist_wheel' and wheel_ok(u['filename']) and not u.get('yanked')]
        if not files:
            sys.exit('%s %s: no wheel for CPython 3.15 on Windows x64 / macOS' % (name, version))
        lines.append('%s==%s%s \\' % (name, version, ' ; ' + marker if marker else ''))
        hashes = sorted(set(u['digests']['sha256'] for u in files))
        lines += ['    --hash=sha256:%s%s' % (h, ' \\' if i < len(hashes) - 1 else '') for i, h in enumerate(hashes)]
        print('%-28s %-12s %d wheels' % (name, version, len(hashes)))
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    print('wrote %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
