#!/usr/bin/env python3
"""Write packaging/requirements-build.txt: every package a packaged build is made from, at ONE version, with the
SHA-256 of each wheel PyPI publishes for it (Windows x64, macOS, pure-Python; CPython 3.12).

    python packaging/pin.py            # rewrite the file from PINS below (asks pypi.org for the hashes)
    python packaging/pin.py --check    # do the file's versions still match PINS? (no network)

The build installs with `pip install --require-hashes --only-binary :all: -r packaging/requirements-build.txt`, so
what is frozen into a reviewer's copy is exactly these files: a new release of a library, or a wheel replaced upstream,
cannot slip in, and pip itself refuses a dependency that is not listed here. To move a version, edit PINS, run this,
build, and run packaging/smoke.py and the unit suite on it.

Why these versions. PyMuPDF is the library every READING goes through, so it is ONE version everywhere: the newest
1.x, which is also what pyproject.toml lets pip install (`PyMuPDF<2`) — the packaged build and the command-line
install read a paper with the same MuPDF. Not 2.x, for reasons that are about reach, not about reading (measured on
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
    ('lxml', '6.1.1', None),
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
def PINS_BY_NAME():
    return [(re.sub(r'[-_.]+', '-', n).lower(), v) for n, v, _ in PINS]


PY_OK = re.compile(r'^(py3|py2\.py3|cp312|cp3(\d+))$')


def wheel_ok(filename):
    """A wheel CPython 3.12 can install on Windows x64 or macOS."""
    m = re.match(r'^.+?-[^-]+?(?:-\d[^-]*)?-([^-]+)-([^-]+)-([^-]+)\.whl$', filename)
    if not m:
        return False
    py, abi, plat = m.groups()
    ok_py = False
    for tag in py.split('.'):
        g = PY_OK.match(tag)
        if g and (tag in ('py3', 'cp312') or (g.group(2) and abi == 'abi3' and int(g.group(2)) <= 12)):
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
    if '--check' in sys.argv:
        with open(OUT, encoding='utf-8') as f:
            have = dict((n.lower().replace('_', '-'), v) for n, v in re.findall(r'^([A-Za-z0-9_.-]+)==(\S+)', f.read(), re.M))
        bad = [(n, v, have.get(n.lower().replace('_', '-'))) for n, v, _ in PINS if v and have.get(n.lower().replace('_', '-')) != v]
        for n, v, h in bad:
            print('%s: PINS says %s, the file says %s' % (n, v, h))
        print('requirements-build.txt %s' % ('is out of step with PINS' if bad else 'matches PINS (%d packages)' % len(have)))
        # a library the pip install depends on must be in the packaged build too: a dependency added to pyproject.toml
        # and not pinned here would be a feature the command-line install has and the packaged one lacks
        with open(os.path.join(os.path.dirname(HERE), 'pyproject.toml'), encoding='utf-8') as f:
            block = re.search(r'^dependencies\s*=\s*\[(.*?)^\]', f.read(), re.M | re.S)
        wanted = re.findall(r'^\s*["\']([A-Za-z0-9_.-]+)', block.group(1) if block else '', re.M)
        norm = lambda n: re.sub(r'[-_.]+', '-', n).lower()
        missing = [n for n in wanted if norm(n) not in have]
        if not wanted:
            print('pyproject.toml: no dependencies read — the check cannot vouch for the pins'); return 1
        print('pyproject.toml: %d dependencies, %s' % (len(wanted), 'all pinned' if not missing else 'NOT pinned for the packaged build: ' + ', '.join(missing)))
        # PyMuPDF is ONE version in both forms: what pip may install (pyproject's range) must hold the pin, and stay below
        # the next major line, or a fresh pip install and the packaged build read with different MuPDFs
        spec = re.search(r'["\']PyMuPDF([^"\']*)["\']', block.group(1) if block else '')
        pin = dict(PINS_BY_NAME()).get('pymupdf', '')
        upper = re.search(r'<\s*(\d+)', spec.group(1)) if spec else None
        in_step = bool(upper) and pin.split('.')[0].isdigit() and int(pin.split('.')[0]) < int(upper.group(1))
        print('PyMuPDF: pinned %s, pyproject.toml allows %s — %s' % (pin, spec.group(1) if spec else '?', 'in step' if in_step else 'OUT OF STEP'))
        return 1 if bad or missing or not in_step else 0
    lines = ['# Written by packaging/pin.py — do not edit by hand. Every package of a packaged build, one version each,',
             '# with the SHA-256 of each wheel PyPI publishes for it (Windows x64, macOS, pure Python; CPython 3.12).',
             '#   pip install --require-hashes --only-binary :all: -r packaging/requirements-build.txt', '']
    for name, version, marker in PINS:
        j = fetch(name, version)
        version = version or j['info']['version']
        files = [u for u in j['urls'] if u['packagetype'] == 'bdist_wheel' and wheel_ok(u['filename']) and not u.get('yanked')]
        if not files:
            sys.exit('%s %s: no wheel for CPython 3.12 on Windows x64 / macOS' % (name, version))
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
