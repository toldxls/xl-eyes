# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the packaged builds — one folder, never one file (a one-file exe unpacks itself to a temp
# folder at every start: slow, and what antivirus heuristics dislike most).
#
#   Windows:  dist/xl-eyes/xl-eyes.exe  (+ _internal/)          -> the zip and the installer
#   macOS:    dist/xl-eyes.app                               -> the .dmg
#
#   pip install --require-hashes --only-binary :all: -r packaging/requirements-build.txt
#   pyinstaller packaging/pxrd.spec --noconfirm
#
# What goes in: every .py under pxrd_review/ (the package's modules, walked) and exactly the data files pyproject.toml
# ships in the wheel (its package-data patterns, read below). Build from a CLEAN checkout — a release build is made by
# the workflow, never from a working copy: a stray file that matches a pattern (data/*.json) would be packed. A stray file
# in a working copy (a cache, a key, a paper) is therefore never packed; packaging/smoke.py checks the result.
import glob, os, re, sys

ROOT = os.path.abspath(os.path.join(SPECPATH, '..'))
PKG = os.path.join(ROOT, 'pxrd_review')
with open(os.path.join(PKG, '__init__.py'), encoding='utf-8') as f:
    VERSION = re.search(r'__version__\s*=\s*["\']([^"\']+)', f.read()).group(1)

modules = []
for d, dirs, files in os.walk(PKG):
    dirs[:] = sorted(x for x in dirs if x != '__pycache__' and not x.startswith('.'))
    for fn in sorted(files):
        if fn.endswith('.py'):
            rel = os.path.relpath(os.path.join(d, fn), ROOT)[:-3].replace(os.sep, '.')
            modules.append(rel[:-len('.__init__')] if rel.endswith('.__init__') else rel)

# The data files are the ones the WHEEL ships: read from [tool.setuptools.package-data] in pyproject.toml, never
# listed a second time here — a file added for the pip install is in the packaged build the same day, and the reverse.
import tomllib
with open(os.path.join(ROOT, 'pyproject.toml'), 'rb') as f:
    PACKAGE_DATA = tomllib.load(f)['tool']['setuptools']['package-data']
datas = []
for package, pats in sorted(PACKAGE_DATA.items()):
    base = os.path.join(ROOT, *package.split('.'))
    for pat in pats:
        for p in sorted(glob.glob(os.path.join(base, *pat.split('/')))):
            if os.path.isfile(p) and not os.path.basename(p).startswith('.'):
                dest = os.path.dirname(os.path.relpath(p, ROOT)).replace(os.sep, '/')
                if (p, dest) not in datas:
                    datas.append((p, dest))
if len(datas) < 10:
    raise SystemExit('pxrd.spec: pyproject.toml names almost no package data (%d files) — refusing to build' % len(datas))
# ---- what the code IS: one digest of every packed .py, for `pxrd manifest` (the modules themselves go into an archive)
sys.path.insert(0, ROOT)
from pxrd_review.exe import source_digest, SOURCES_DIGEST, LIBRARIES
GEN = os.path.join(ROOT, 'build', 'pxrd_generated')
os.makedirs(GEN, exist_ok=True)
with open(os.path.join(GEN, SOURCES_DIGEST), 'w', encoding='utf-8') as f:
    f.write(source_digest(PKG) + '\n')
datas += [(os.path.join(GEN, SOURCES_DIGEST), '.')]

# ---- licences. The bundle redistributes other people's work: each library's own licence file travels with it, and
# the texts the binaries inside them need (the AGPL for PyMuPDF / MuPDF, Apache-2.0 for OpenSSL, the PSF licence for
# Python itself). THIRD-PARTY.txt is written HERE, from the versions actually packed — never typed by hand.
import importlib.metadata as _md
from PyInstaller.utils.hooks import copy_metadata
import pymupdf as _pymupdf

lic_rows = []
for dist in LIBRARIES:
    datas += copy_metadata(dist)                              # `pxrd manifest` reads the versions the build runs on
    d = _md.distribution(dist)
    meta = d.metadata
    licence = (meta.get('License-Expression') or '').strip()
    if not licence:
        licence = '; '.join(c.split('::')[-1].strip() for c in (meta.get_all('Classifier') or []) if c.startswith('License ::'))
    if not licence:
        licence = ((meta.get('License') or '').strip().splitlines() or [''])[0][:70]
    found = 0
    for f in d.files or []:
        base = os.path.basename(str(f))
        if re.match(r'(?i)(LICEN[CS]E|COPYING|NOTICE|AUTHORS)', base) and os.path.isfile(str(f.locate())):
            datas.append((str(f.locate()), 'licenses/%s' % meta['Name']))
            found += 1
    lic_rows.append((meta['Name'], d.version, licence or 'see its licence file', found))

py_licence = next((p for p in (os.path.join(sys.base_prefix, 'LICENSE.txt'),
                               os.path.join(sys.base_prefix, 'lib', 'python%d.%d' % sys.version_info[:2], 'LICENSE.txt'),
                               os.path.join(sys.base_prefix, 'Resources', 'English.lproj', 'License.rtf')) if os.path.isfile(p)), None)
if not py_licence:
    raise SystemExit('pxrd.spec: the Python licence file was not found under %s — a build is not shipped without it' % sys.base_prefix)
py_copy = os.path.join(GEN, 'Python-LICENSE' + os.path.splitext(py_licence)[1])
with open(py_licence, 'rb') as f_in, open(py_copy, 'wb') as f_out:
    f_out.write(f_in.read())
datas += [(py_copy, 'licenses'), (os.path.join(SPECPATH, 'licenses', 'AGPL-3.0.txt'), 'licenses'),
          (os.path.join(SPECPATH, 'licenses', 'Apache-2.0.txt'), 'licenses')]

with open(os.path.join(SPECPATH, 'THIRD-PARTY.txt'), encoding='utf-8') as f:
    third = f.read()
table = '\n'.join('  %-20s %-12s %s' % (n, v, l) for n, v, l, _ in lic_rows)
third = (third.replace('@VERSION@', VERSION).replace('@PYTHON@', '%d.%d.%d' % sys.version_info[:3]).replace('@LIBRARIES@', table)
              .replace('@PYMUPDF@', _pymupdf.__version__).replace('@MUPDF@', _pymupdf.mupdf_version))
if '@' in re.sub(r'\S+@\S+\.\S+', '', third):
    raise SystemExit('pxrd.spec: THIRD-PARTY.txt still holds a placeholder')
with open(os.path.join(GEN, 'THIRD-PARTY.txt'), 'w', encoding='utf-8') as f:
    f.write(third)
datas += [(os.path.join(ROOT, n), '.') for n in ('LICENSE', 'NOTICE')]
datas += [(os.path.join(GEN, 'THIRD-PARTY.txt'), '.')]

# python-docx finds its part templates as docx/parts/../templates/<name>. Its modules are packed in the archive, so
# no docx/parts FOLDER exists on disk — and on macOS / Linux a path THROUGH a missing folder does not resolve (Windows
# folds the '..' first). Without it, the first Word comment written fails: every flagged entry. One file puts it there.
keep = os.path.join(ROOT, 'build', 'pxrd_keep', 'why-this-folder-exists.txt')
os.makedirs(os.path.dirname(keep), exist_ok=True)
with open(keep, 'w', encoding='utf-8') as f:
    f.write('python-docx reads ../templates/ relative to this folder; the folder has to exist.\n')
datas += [(keep, 'docx/parts')]

a = Analysis(
    [os.path.join(SPECPATH, 'pxrd_entry.py')],
    pathex=[ROOT],
    hiddenimports=modules,
    datas=datas,
    # nothing that installs or builds code belongs in a reviewer's copy; tkinter is never used
    excludes=['pip', 'setuptools', 'wheel', 'ensurepip', 'venv', 'tkinter', '_tkinter', 'idlelib', 'lib2to3', 'pydoc_data',
              'PyInstaller', 'IPython', 'pytest'],
    noarchive=False,
)
pyz = PYZ(a.pure)

version_file = None
if sys.platform == 'win32':
    # the file's Properties > Details: what it is and which version — never required for the build
    try:
        from PyInstaller.utils.win32.versioninfo import (VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable,
                                                         StringStruct, VarFileInfo, VarStruct)
        nums = tuple(int(x) for x in (re.findall(r'\d+', VERSION) + ['0', '0', '0', '0'])[:4])
        vs = VSVersionInfo(
            ffi=FixedFileInfo(filevers=nums, prodvers=nums, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
            kids=[StringFileInfo([StringTable('040904B0', [
                      StringStruct('FileDescription', 'PXRD mineral-review tool'),
                      StringStruct('FileVersion', VERSION), StringStruct('InternalName', 'xl-eyes'),
                      StringStruct('OriginalFilename', 'xl-eyes.exe'), StringStruct('ProductName', 'xl-eyes'),
                      StringStruct('ProductVersion', VERSION)])]),
                  VarFileInfo([VarStruct('Translation', [1033, 1200])])])
        os.makedirs(os.path.join(SPECPATH, '..', 'build'), exist_ok=True)
        version_file = os.path.join(SPECPATH, '..', 'build', 'pxrd_version_info.txt')
        with open(version_file, 'w', encoding='utf-8') as f:
            f.write(str(vs))
    except Exception as ex:
        print('pxrd.spec: no version resource (%s)' % ex)
        version_file = None

# The icon: one drawing (packaging/icons/xl-eyes.svg), made into the two forms by packaging/icons/make.py.
ICONS = os.path.join(SPECPATH, 'icons')

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='xl-eyes',
    icon=os.path.join(ICONS, 'xl-eyes.ico') if sys.platform == 'win32' else None,
    # a console program on Windows: the sub-commands print, the review window's log is visible, and closing the
    # window stops the tool. On macOS the same binary runs windowless from the .app and prints in a terminal.
    console=(sys.platform != 'darwin'),
    upx=False,                       # packed binaries are a classic antivirus false positive
    version=version_file,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='xl-eyes')

if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='xl-eyes.app',
        icon=os.path.join(ICONS, 'xl-eyes.icns'),
        bundle_identifier='io.github.toldxls.xl-eyes',
        version=VERSION,
        info_plist={'CFBundleShortVersionString': VERSION, 'CFBundleVersion': VERSION,
                    'CFBundleDisplayName': 'xl-eyes', 'NSHighResolutionCapable': True,
                    'LSMinimumSystemVersion': '11.0'},
    )
