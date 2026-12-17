# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the packaged builds — one folder, never one file (a one-file exe unpacks itself to a temp
# folder at every start: slow, and what antivirus heuristics dislike most).
#
#   Windows:  dist/pxrd-review/pxrd.exe  (+ _internal/)          -> the zip and the installer
#   macOS:    dist/pxrd-review.app                               -> the .dmg
#
#   pip install . pyinstaller && pyinstaller packaging/pxrd.spec --noconfirm
#
# What goes in is LISTED, never discovered by importing or by sweeping the source folder: the package's own modules
# (every .py under pxrd_review/) and exactly the data files pyproject.toml ships in the wheel (read from it below). A stray file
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
# the licences travel with the bundle (PyMuPDF is AGPL: see packaging/THIRD-PARTY.txt)
datas += [(os.path.join(ROOT, n), '.') for n in ('LICENSE', 'NOTICE')]
datas += [(os.path.join(SPECPATH, 'THIRD-PARTY.txt'), '.')]
# each library's own metadata: `pxrd manifest` reports the versions the build really runs on (checked against the pins)
from PyInstaller.utils.hooks import copy_metadata
for dist in ('PyMuPDF', 'python-docx', 'lxml', 'openpyxl', 'Flask', 'Werkzeug', 'Jinja2', 'certifi'):
    datas += copy_metadata(dist)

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
                      StringStruct('FileVersion', VERSION), StringStruct('InternalName', 'pxrd'),
                      StringStruct('OriginalFilename', 'pxrd.exe'), StringStruct('ProductName', 'pxrd-review'),
                      StringStruct('ProductVersion', VERSION)])]),
                  VarFileInfo([VarStruct('Translation', [1033, 1200])])])
        os.makedirs(os.path.join(SPECPATH, '..', 'build'), exist_ok=True)
        version_file = os.path.join(SPECPATH, '..', 'build', 'pxrd_version_info.txt')
        with open(version_file, 'w', encoding='utf-8') as f:
            f.write(str(vs))
    except Exception as ex:
        print('pxrd.spec: no version resource (%s)' % ex)
        version_file = None

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='pxrd',
    # a console program on Windows: the sub-commands print, the review window's log is visible, and closing the
    # window stops the tool. On macOS the same binary runs windowless from the .app and prints in a terminal.
    console=(sys.platform != 'darwin'),
    upx=False,                       # packed binaries are a classic antivirus false positive
    version=version_file,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='pxrd-review')

if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='pxrd-review.app',
        icon=None,
        bundle_identifier='io.github.xl-eyes.pxrd-review',
        version=VERSION,
        info_plist={'CFBundleShortVersionString': VERSION, 'CFBundleVersion': VERSION,
                    'CFBundleDisplayName': 'pxrd-review', 'NSHighResolutionCapable': True,
                    'LSMinimumSystemVersion': '11.0'},
    )
