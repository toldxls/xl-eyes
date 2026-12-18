#!/usr/bin/env python3
"""Turn a finished PyInstaller build (dist/) into what a reviewer downloads, in dist/out/:

    Windows   xl-eyes-<version>-windows-x64.zip           the folder, with its read-me — unzip anywhere and run xl-eyes.exe
              (the installer, -setup.exe, is made from the same folder by packaging/windows-installer.iss)
    macOS     xl-eyes-<version>-macos-<arm64|x86_64>.dmg  the app, a shortcut to Applications, its read-me

and a SHA256SUMS file beside them. The names are the ones `pxrd_review.update.bundle_suffixes` looks for in a release.

    python packaging/package.py            # after: pyinstaller packaging/pxrd.spec --noconfirm
"""
import hashlib, os, platform, re, shutil, subprocess, sys, time, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIST = os.path.join(ROOT, 'dist')
OUT = os.path.join(DIST, 'out')


def version():
    with open(os.path.join(ROOT, 'pxrd_review', '__init__.py'), encoding='utf-8') as f:
        return re.search(r'__version__\s*=\s*["\']([^"\']+)', f.read()).group(1)


def readme(name, v):
    with open(os.path.join(HERE, name), encoding='utf-8') as f:
        return f.read().replace('@VERSION@', v)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def windows(v):
    src = os.path.join(DIST, 'xl-eyes')
    if not os.path.isfile(os.path.join(src, 'xl-eyes.exe')):
        sys.exit('no build at %s — run pyinstaller packaging/pxrd.spec first' % src)
    out = os.path.join(OUT, 'xl-eyes-%s-windows-x64.zip' % v)
    top = 'xl-eyes-%s' % v
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        # the zip's read-me goes into the ZIP, not into the build folder: the installer packs that folder, and "unzip
        # the whole folder" is not what an installed copy should say (it has its own, README-windows-installed.txt).
        # With a byte-order mark and CRLF: Notepad on older Windows reads it as UTF-8 only then.
        z.writestr(top + '/READ ME FIRST.txt', ('\ufeff' + readme('README-windows.txt', v).replace('\n', '\r\n')).encode('utf-8'))
        for d, dirs, files in os.walk(src):
            dirs.sort()
            for fn in sorted(files):
                p = os.path.join(d, fn)
                z.write(p, os.path.join(top, os.path.relpath(p, src)).replace(os.sep, '/'))
    return [out]


def disk_image(cmd, out, tries=5, wait=10, run=subprocess.run, sleep=time.sleep):
    """`hdiutil create`, tried again when it could not. It mounts a scratch volume to fill, and on a machine where
    something else is looking at new volumes (a build machine's indexer, a scanner) the unmount is at times refused:
    "hdiutil: create failed - Resource busy" — the image is fine a few seconds later. Every refusal is printed; one
    that repeats `tries` times is a failure. -> the number of the try that made the image."""
    for n in range(1, tries + 1):
        r = run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if r.returncode == 0 and os.path.isfile(out):
            return n
        print('hdiutil create, try %d of %d: exit %s — %s' % (n, tries, r.returncode, (r.stderr or '').strip() or 'no image written'), file=sys.stderr, flush=True)
        if os.path.lexists(out):
            os.remove(out)                                   # never a half-written image under the release's name
        if n < tries:
            sleep(wait * n)
    sys.exit('no disk image after %d tries: %s' % (tries, out))


def macos(v):
    app = os.path.join(DIST, 'xl-eyes.app')
    if not os.path.isdir(app):
        sys.exit('no build at %s — run pyinstaller packaging/pxrd.spec first' % app)
    arch = 'arm64' if platform.machine() == 'arm64' else 'x86_64'
    stage = os.path.join(DIST, 'dmg')
    shutil.rmtree(stage, ignore_errors=True); os.makedirs(stage)
    # ditto keeps the bundle exactly (symlinks, permissions, the signature's extended attributes)
    subprocess.run(['ditto', app, os.path.join(stage, 'xl-eyes.app')], check=True)
    os.symlink('/Applications', os.path.join(stage, 'Applications'))
    with open(os.path.join(stage, 'READ ME FIRST.txt'), 'w', encoding='utf-8') as f:
        f.write(readme('README-macos.txt', v))
    out = os.path.join(OUT, 'xl-eyes-%s-macos-%s.dmg' % (v, arch))
    if os.path.exists(out):
        os.remove(out)
    disk_image(['hdiutil', 'create', '-volname', 'xl-eyes %s' % v, '-srcfolder', stage, '-fs', 'HFS+', '-format', 'UDZO',
                '-imagekey', 'zlib-level=9', '-ov', out], out)
    shutil.rmtree(stage, ignore_errors=True)
    return [out]


def installer_readme(v):
    """The read-me the Windows installer puts beside the installed tool (dist/installer/READ ME.txt)."""
    d = os.path.join(DIST, 'installer'); os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'READ ME.txt'), 'wb') as f:
        f.write(('\ufeff' + readme('README-windows-installed.txt', v).replace('\n', '\r\n')).encode('utf-8'))


def sums():
    """SHA256SUMS over everything in dist/out (the installer is added after this ran once: run it again with --sums)."""
    names = sorted(n for n in os.listdir(OUT) if not n.startswith('SHA256SUMS') and os.path.isfile(os.path.join(OUT, n)))
    tag = 'windows-x64' if sys.platform == 'win32' else 'macos-%s' % ('arm64' if platform.machine() == 'arm64' else 'x86_64')
    path = os.path.join(OUT, 'SHA256SUMS-%s.txt' % tag)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        for n in names:
            f.write('%s  %s\n' % (sha256(os.path.join(OUT, n)), n))
    for n in names:
        print('%s  %s  (%.1f MB)' % (sha256(os.path.join(OUT, n)), n, os.path.getsize(os.path.join(OUT, n)) / 1e6))
    return path


def main():
    v = version()
    if '--print-version' in sys.argv:
        print(v); return
    if '--print-version-numeric' in sys.argv:
        # four numbers, for Windows' version fields: 0.23.0 -> 0.23.0.0, 0.23.0rc1 -> 0.23.0.1
        print('.'.join((re.findall(r'\d+', v) + ['0', '0', '0', '0'])[:4])); return
    os.makedirs(OUT, exist_ok=True)
    if '--sums' not in sys.argv:
        if sys.platform == 'win32':
            windows(v); installer_readme(v)
        elif sys.platform == 'darwin':
            macos(v)
        else:
            sys.exit('packaged builds are made on Windows and macOS')
    sums()


if __name__ == '__main__':
    main()
