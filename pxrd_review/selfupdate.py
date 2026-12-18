#!/usr/bin/env python3
"""
selfupdate — a packaged build (xl-eyes.exe / xl-eyes.app) puts a newer release in its own place.

The command-line install upgrades with pip. A packaged build has no pip, and cannot overwrite the files it is running
from, so the same "Update now" is done in three steps, by two copies of the tool:

  stage    the RUNNING tool. The release's build for this system is downloaded, its SHA-256 compared with the one the
           release publishes (no hash, no update), unpacked BESIDE this copy, and asked to test itself (`selftest`).
           Nothing of the running copy is touched: whatever goes wrong ends here, and the old copy goes on as it was.
  finish   the NEW copy, started from where it was unpacked, once the old tool has closed. The new files are copied
           beside the old ones; then each old entry is moved aside and the new one into its place (two renames), and
           the result is asked for its version. Anything wrong, and the old files go back. Then the tool is opened
           again, on the same port, so the open tab finds it.
  sweep    the tool, at its next start: what the two steps left beside it is removed.

Where "beside" is:   macOS    the folder that holds xl-eyes.app (Applications)         — the entry replaced is the app
                     Windows  the folder that holds xl-eyes.exe and _internal          — the entries are those two (and
                              the zip's read-me where there is one): the folder itself, its shortcuts and the
                              installer's uninstaller stay as they are
The finish step is Python, not a shell script: one code path on both systems, and one the unit tests can run.
`pxrd update --from-file <download> --sha256 <hash>` does the same from a file already on disk (the build's own test).
"""
import os, sys, json, time, shutil, hashlib, zipfile, tempfile, subprocess, urllib.request

STAGE, NEW, OLD = '.xl-eyes-update', '.xl-eyes-new', '.xl-eyes-old'      # beside the copy; removed by sweep()
LOCK = '.stager.pid'                                # in STAGE: the process that is staging there
LOCK_FRESH = 3600.0                                 # seconds a mark is believed: an update takes minutes
HANDOVER = 'reopen.json'                            # in the cache folder: the open tab's port and token, for the tool reopened through macOS
APP, EXE = 'xl-eyes.app', 'xl-eyes.exe'
MAX_BYTES = 600 * 1000 * 1000                       # no build is near this: a download that passes it is not one
NEED_FREE = 700 * 1000 * 1000                       # the download, the unpacked copy and the old copy, for a moment
RESULT = 'update_result.json'                       # in the cache folder: how the last finish ended
INNO_KEY = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\{FFB1BAE6-2872-4719-A8AB-12FE52E8B996}_is1'


class UpdateError(Exception):
    """The update stops here, with this sentence for the reviewer. Nothing of the running copy was changed."""


def _download_prefix():
    from pxrd_review import update as U
    return 'https://github.com/%s/releases/download/' % U.REPO


# ------------------------------------------------------------------ where this copy is
def asset_suffix(platform=None, machine=None):
    """How a release names the file THIS copy updates from (the zip on Windows, also for an installed copy: its
    contents are what is replaced), or None where no build is made."""
    import platform as _pf
    platform = platform or sys.platform
    if platform == 'win32':
        return '-windows-x64.zip'
    if platform == 'darwin':
        return '-macos-%s.dmg' % ('arm64' if (machine or _pf.machine()) == 'arm64' else 'x86_64')
    return None


def layout(exe=None, platform=None):
    """{'container', 'exe' (inside it), 'entry' (the name that IS the copy, macOS)} for a packaged build's executable,
    or None when it is not laid out as one."""
    exe = os.path.abspath(exe or sys.executable); platform = platform or sys.platform
    if platform == 'darwin':
        macos = os.path.dirname(exe); contents = os.path.dirname(macos); app = os.path.dirname(contents)
        if os.path.basename(macos) != 'MacOS' or os.path.basename(contents) != 'Contents' or not app.lower().endswith('.app'):
            return None
        box = os.path.dirname(app)
        return {'container': box, 'exe': os.path.relpath(exe, box), 'entry': os.path.basename(app)}
    if platform == 'win32':
        return {'container': os.path.dirname(exe), 'exe': os.path.basename(exe), 'entry': None}
    return None


def why_not(exe=None):
    """'' when this copy can be replaced where it is — else the sentence that says why not (the page then offers the
    download, as it always did)."""
    from pxrd_review import paths as P
    if not P.frozen():
        return 'this is not a packaged build'
    lay = layout(exe)
    if not lay:
        return 'this copy is not laid out as a packaged build'
    box = lay['container']
    if sys.platform == 'darwin' and '/AppTranslocation/' in box + '/':
        return ('macOS is running this copy from a temporary place, because it was opened from where it was downloaded: '
                'drag xl-eyes into Applications and open it from there')
    if not os.access(box, os.W_OK):
        if sys.platform == 'darwin' and (box.startswith('/Volumes/') or _read_only(box)):
            return 'this copy is running from the disk image: drag xl-eyes into Applications and open it from there'
        return 'the folder this copy is in cannot be written to from this account: %s' % box
    try:
        if shutil.disk_usage(box).free < NEED_FREE:
            return 'less than %d MB is free where this copy is: %s' % (NEED_FREE // 1000000, box)
    except OSError:
        pass
    return ''


def _read_only(path):
    try:
        return bool(os.statvfs(path).f_flag & os.ST_RDONLY)
    except (OSError, AttributeError):
        return False


# ------------------------------------------------------------------ processes
def alive(pid):
    """Is a process with this id running?"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == 'nt':
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p; k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]; k.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k.OpenProcess(0x00100000, 0, pid)               # SYNCHRONIZE
        if not h:
            return ctypes.GetLastError() == 5               # access denied: there is one, and it is not ours to ask
        try:
            return k.WaitForSingleObject(h, 0) == 0x102     # WAIT_TIMEOUT: still running
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    # it answers — but a process that has ENDED and whose parent has not collected it yet (a zombie) answers too, for as
    # long as the parent takes. It runs nothing and holds no file: for an update it has closed. (The finish step once
    # waited its whole patience for a tool that had already gone, and changed nothing.)
    try:
        ps = '/bin/ps' if os.path.exists('/bin/ps') else 'ps'
        r = subprocess.run([ps, '-o', 'stat=', '-p', str(pid)], capture_output=True, text=True, timeout=10)
        state = (r.stdout or '').strip()
        if r.returncode == 0 and state:
            return not state.startswith('Z')
        return r.returncode == 0                            # no such line: it went between the two questions
    except (OSError, subprocess.SubprocessError):
        return True


def _wait_gone(pid, seconds):
    end = time.monotonic() + seconds
    while alive(pid):
        if time.monotonic() > end:
            return False
        time.sleep(0.2)
    return True


def others(exe=None):
    """The OTHER processes running this copy (ids): a second window of the tool, not this process, its parents (the
    launcher) or its children (the pdf workers). macOS only — there a running copy can be moved from under itself and
    would then fail one page at a time; Windows refuses the move instead, which finish() answers by putting it back."""
    if sys.platform != 'darwin':
        return []
    exe = os.path.realpath(exe or sys.executable)
    try:
        out = subprocess.run(['/bin/ps', '-axww', '-o', 'pid=,ppid=,comm='], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    procs = {}
    for ln in out.splitlines():
        parts = ln.strip().split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            procs[int(parts[0])] = (int(parts[1]), parts[2])
    mine = {os.getpid()}
    p = os.getpid()
    while p in procs and procs[p][0] not in mine and procs[p][0] > 1:      # up: whoever started this process
        p = procs[p][0]; mine.add(p)
    grew = True
    while grew:                                                             # down: what this family started
        grew = False
        for pid, (ppid, _) in procs.items():
            if ppid in mine and pid not in mine:
                mine.add(pid); grew = True
    return sorted(pid for pid, (_, comm) in procs.items() if pid not in mine and os.path.realpath(comm) == exe)


# ------------------------------------------------------------------ files
def _clear(path):
    """Remove whatever is at `path` (a link is unlinked, never followed). True when nothing is left."""
    try:
        if os.path.islink(path) or os.path.isfile(path):
            os.unlink(path)
        elif os.path.isdir(path):
            def again(fn, p, _exc):                         # Windows: a read-only file is not deleted until it is writable
                try:
                    os.chmod(p, 0o700); fn(p)
                except OSError:
                    pass
            shutil.rmtree(path, onerror=again)
    except OSError:
        pass
    return not os.path.lexists(path)


def _retry(fn, *args, seconds=30.0):
    """A move on Windows is refused while a closing process (a pdf worker, a virus scanner) still holds a file."""
    end = time.monotonic() + seconds
    while True:
        try:
            return fn(*args)
        except OSError:
            if os.name != 'nt' or time.monotonic() > end:
                raise
            time.sleep(0.5)


def _copy(src, dst):
    if os.path.isdir(src) and not os.path.islink(src):
        if sys.platform == 'darwin':
            # ditto keeps an app bundle exactly: links, permissions, what its signature covers
            subprocess.run(['/usr/bin/ditto', src, dst], check=True, capture_output=True, timeout=900)
        else:
            shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy2(src, dst, follow_symlinks=False)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def download(url, dest, sha256, size=None, say=None, opener=None):
    """One release file to `dest`, read as it arrives and kept only when its SHA-256 is the published one."""
    from pxrd_review import update as U
    if not str(url).startswith(_download_prefix()):
        raise UpdateError('not a download of this project\'s releases: %s' % url)
    if not (sha256 and len(sha256) == 64):
        raise UpdateError('the release publishes no SHA-256 for this download: nothing is installed without one')
    req = urllib.request.Request(url, headers={'User-Agent': 'pxrd-review/%s' % U.installed(), 'Accept': '*/*'})
    h = hashlib.sha256(); n = 0; told = 0.0
    try:
        with (opener or (lambda r: urllib.request.urlopen(r, timeout=30, context=U._ssl_context())))(req) as r, open(dest, 'wb') as f:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                n += len(chunk)
                if n > MAX_BYTES:
                    raise UpdateError('the download is larger than any build of this tool: stopped')
                h.update(chunk); f.write(chunk)
                if say and time.monotonic() - told > 0.5:
                    told = time.monotonic()
                    say('downloading: %d MB%s' % (n // 1000000, (' of %d' % (size // 1000000)) if size else ''), replace=True)
    except UpdateError:
        _clear(dest); raise
    except Exception as ex:
        _clear(dest)
        raise UpdateError('the download did not complete (%s)' % ex)
    if h.hexdigest() != sha256.lower():
        _clear(dest)
        raise UpdateError('the download is not the file the release published (its SHA-256 differs): nothing was installed')
    return dest


# A disk image is opened hidden (no Finder window, nothing on the desktop) and read-only, at a folder of our own.
# hdiutil first; macOS 27 calls it deprecated and names diskutil's form, which older systems do not have: so both.
ATTACH = (lambda a, m: ['/usr/bin/hdiutil', 'attach', a, '-nobrowse', '-readonly', '-noautoopen', '-mountpoint', m],
          lambda a, m: ['/usr/sbin/diskutil', 'image', 'attach', '--mountOptions', 'nobrowse', '--readOnly', '--mountPoint', m, a])
DETACH = (lambda a, m: ['/usr/bin/hdiutil', 'detach', m, '-force'],
          lambda a, m: ['/usr/sbin/diskutil', 'eject', 'force', m])


def _image(ways, archive, mnt):
    """Run the first of `ways` that works. None when one did — else what the last one said."""
    said = 'no tool to open it'
    for way in ways:
        try:
            r = subprocess.run(way(archive, mnt), capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as ex:
            said = str(ex); continue
        if r.returncode == 0:
            return None
        said = (r.stderr or r.stdout or '').strip()[-200:]
    return said


def unpack(archive, stage):
    """The build inside a downloaded file, into `stage`. Returns the folder that holds its entries (the app, or
    xl-eyes.exe and _internal)."""
    low = archive.lower()
    if low.endswith('.zip'):
        root = os.path.realpath(stage)
        with zipfile.ZipFile(archive) as z:
            for m in z.infolist():
                target = os.path.realpath(os.path.join(root, m.filename))
                if os.path.isabs(m.filename) or not (target == root or target.startswith(root + os.sep)):
                    raise UpdateError('the archive names a file outside itself: %s' % m.filename)
            z.extractall(root)
        tops = [d for d in sorted(os.listdir(root)) if os.path.isfile(os.path.join(root, d, EXE))]
        if len(tops) != 1:
            raise UpdateError('the archive does not hold one copy of the tool')
        return os.path.join(root, tops[0])
    if low.endswith('.dmg'):
        mnt = tempfile.mkdtemp(prefix='xl-eyes-image-')
        try:
            said = _image(ATTACH, archive, mnt)
            if said is not None:
                raise UpdateError('the disk image could not be opened (%s)' % said)
            try:
                app = os.path.join(mnt, APP)
                if os.path.islink(app) or not os.path.isdir(app):
                    raise UpdateError('the disk image does not hold the app')
                _copy(app, os.path.join(stage, APP))
            finally:
                _image(DETACH, archive, mnt)
        finally:
            try:
                os.rmdir(mnt)
            except OSError:
                pass
        return stage
    raise UpdateError('not a build of this tool: %s' % os.path.basename(archive))


def _fresh_env(extra=None):
    """The environment another COPY of the tool is started in: PyInstaller hands its own children the running copy's
    folders, and a different copy has to find its own."""
    env = dict(os.environ)
    for k in list(env):
        if k.startswith('_PYI_') or k in ('_MEIPASS2',):
            del env[k]
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    env.update(extra or {})
    return env


def _hidden():
    return {'creationflags': 0x08000000} if os.name == 'nt' else {}        # CREATE_NO_WINDOW: no console flashes up


def ask_version(exe, timeout=180):
    """What a copy says it is (`manifest`), or None."""
    try:
        r = subprocess.run([exe, 'manifest'], capture_output=True, text=True, timeout=timeout, env=_fresh_env({'PXRD_NO_UPDATE_CHECK': '1'}),
                           stdin=subprocess.DEVNULL, **_hidden())
        return json.loads(r.stdout).get('version') if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def self_test(exe, timeout=900):
    """(passed, the end of what it printed) — the new copy's own `selftest`, in a state folder of its own."""
    home = tempfile.mkdtemp(prefix='xl-eyes-selftest-')
    try:
        r = subprocess.run([exe, 'selftest'], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                           env=_fresh_env({'PXRD_NO_UPDATE_CHECK': '1', 'PXRD_REVIEW_HOME': home}), cwd=home, **_hidden())
        return r.returncode == 0, ((r.stdout or '') + (r.stderr or ''))[-600:]
    except (OSError, subprocess.SubprocessError) as ex:
        return False, str(ex)
    finally:
        _clear(home)


# ------------------------------------------------------------------ stage
def _pairs(src, box, lay):
    """[staged name, name it takes in the container]: the app under the name this copy has (a renamed app keeps its
    name); on Windows the exe, its _internal, and any other file of the build that is beside this copy too."""
    if lay.get('entry'):
        return [[APP, lay['entry']]]
    must = {EXE, '_internal'}
    return [[n, n] for n in sorted(os.listdir(src)) if not n.startswith('.') and (n in must or os.path.lexists(os.path.join(box, n)))]


def stage(info=None, archive=None, sha256=None, say=None):
    """Bring the newer build beside this copy and test it. Returns what finish needs; raises UpdateError with nothing
    changed. `info` is update.check()'s answer; `archive` + `sha256` a file already on disk instead of the download."""
    from pxrd_review import paths as P
    def tell(msg, replace=False):
        if say:
            say(msg, replace=replace)
    why = why_not()
    if why:
        raise UpdateError(why)
    lay = layout(); box = lay['container']
    more = others()
    if more:
        raise UpdateError('another xl-eyes window is open (process %s): close it first, then update' % ', '.join(str(p) for p in more))
    sdir = os.path.join(box, STAGE)
    if stager_alive(sdir):
        raise UpdateError('an update is already being prepared here')
    if not _clear(sdir):
        raise UpdateError('what an earlier update left could not be removed: %s' % sdir)
    try:
        os.mkdir(sdir, 0o700)
    except OSError as ex:                                   # (Windows tells a folder's permissions only when it is written to)
        raise UpdateError('the folder this copy is in cannot be written to from this account: %s (%s)' % (box, ex))
    _MINE.add(os.path.realpath(sdir))                       # this process's own sweep must not take it either
    try:
        with open(os.path.join(sdir, LOCK), 'w') as f:
            f.write(str(os.getpid()))
        expect = None; fetched = None
        if archive is None:
            info = info or {}
            expect = info.get('release')
            if not info.get('update'):
                raise UpdateError('the latest release lists no build for this system to update from')
            os.makedirs(P.cache_dir(), exist_ok=True)
            fetched = archive = os.path.join(P.cache_dir(), 'update-' + os.path.basename(info.get('update_name') or 'download') )
            tell('downloading %s' % (info.get('update_name') or ''))
            download(info['update'], archive, info.get('update_sha256'), size=info.get('update_size'), say=say)
            tell('downloaded, and it is the file the release published (SHA-256 %s…)' % info['update_sha256'][:12])
        else:
            if not (sha256 and len(sha256) == 64 and sha256_of(archive) == sha256.lower()):
                raise UpdateError('%s does not have the SHA-256 given: nothing was installed' % os.path.basename(archive))
            tell('%s has the SHA-256 given' % os.path.basename(archive))
        try:
            tell('unpacking')
            src = unpack(archive, sdir)
        finally:
            if fetched:
                _clear(fetched)
        new_exe = os.path.join(src, APP, 'Contents', 'MacOS', os.path.basename(lay['exe'])) if lay.get('entry') else os.path.join(src, EXE)
        if not os.path.isfile(new_exe):
            raise UpdateError('the download does not hold the tool')
        tell('testing the new copy (its own selftest) …')
        ok, tail = self_test(new_exe)
        if not ok:
            raise UpdateError('the new copy did not pass its own test on this machine — nothing was changed.\n%s' % tail.strip())
        version = ask_version(new_exe)
        if not version or (expect and version != expect):
            raise UpdateError('the new copy says it is %s, not %s — nothing was changed' % (version or 'nothing', expect or 'a version'))
        tell('the new copy (%s) passed its test' % version)
        return {'container': box, 'src': src, 'pairs': _pairs(src, box, lay), 'exe': lay['exe'], 'new_exe': new_exe, 'version': version}
    except BaseException as ex:
        _MINE.discard(os.path.realpath(sdir))
        _clear(sdir)
        if isinstance(ex, (OSError, subprocess.SubprocessError, zipfile.BadZipFile)):
            raise UpdateError('the new copy could not be prepared here (%s) — nothing was changed' % ex)
        raise


_MINE = set()                                               # the stage folders THIS process is preparing, or has handed on


def stager_alive(sdir):
    """Is `sdir` in use right now — being prepared by this process or another, or run from by a finish step? (The
    tool's sweep starts a few seconds after it opens: an update begun in those seconds lost its unpacked copy to it.)"""
    if os.path.realpath(sdir) in _MINE:
        return True
    lock = os.path.join(sdir, LOCK)
    try:
        with open(lock) as f:
            pid = int(f.read().strip() or 0)
        age = time.time() - os.path.getmtime(lock)
    except (OSError, ValueError):
        return False
    # a mark names its holder by a number, and numbers are given out again: one older than an update could take is
    # left over, whoever answers to it now (an update prepared from a terminal left its stage until the next start)
    return pid != os.getpid() and age < LOCK_FRESH and alive(pid)


def abandon(st_or_box):
    """A stage that will not be finished after all (the hand-over failed): given up, and removed — left claimed, every
    further Update now of this session answered 'an update is already being prepared here'."""
    box = st_or_box['container'] if isinstance(st_or_box, dict) else st_or_box
    sdir = os.path.join(box, STAGE)
    _MINE.discard(os.path.realpath(sdir))
    _clear(sdir)


def launch_finish(st, relaunch=None, env_extra=None, cwd=None):
    """Start the new copy's finish step, detached: it waits for THIS process to end, then takes its place."""
    from pxrd_review import paths as P, update as U
    cmd = [st['new_exe'], 'update', '--finish', '--container', st['container'], '--src', st['src'], '--pairs', json.dumps(st['pairs']),
           '--exe', st['exe'], '--pid', str(os.getpid()), '--version', st['version'], '--was', U.installed()]
    if relaunch:
        cmd += ['--relaunch', json.dumps(list(relaunch))]
        if finder_launched():
            cmd += ['--as-app']
    cwd = cwd or os.getcwd()
    box = os.path.realpath(st['container']) + os.sep
    if (os.path.realpath(cwd) + os.sep).startswith(box) or not os.path.isdir(cwd):
        cwd = os.path.expanduser('~')                       # never from inside what is about to be moved
    cmd += ['--cwd', cwd]
    os.makedirs(P.cache_dir(), exist_ok=True)
    _clear(os.path.join(P.cache_dir(), RESULT))
    log = open(os.path.join(P.cache_dir(), 'update.log'), 'ab')
    kw = {'stdin': subprocess.DEVNULL, 'stdout': log, 'stderr': log, 'cwd': cwd, 'env': _fresh_env(env_extra), 'close_fds': True}
    if os.name == 'nt':
        kw['creationflags'] = 0x08000000 | 0x00000200       # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    else:
        kw['start_new_session'] = True
    try:
        helper = subprocess.Popen(cmd, **kw)
    finally:
        log.close()
    try:                                                    # the unpacked copy is the finish step's now: marked with ITS process, so
        with open(os.path.join(st['container'], STAGE, LOCK), 'w') as f:     # that the reopened tool's sweep waits for it to end
            f.write(str(helper.pid))
    except OSError:
        pass
    return helper


def took_over(helper, seconds=4.0):
    """Did the finish step accept the job? It waits for this process to end, so one that is still running a few
    seconds on has; one that has ended refused (it is not the copy staged here, an argument it will not take) — and
    this tool must then NOT close: nothing would come back."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if helper.poll() is not None:
            return False
        time.sleep(0.2)
    return True


# ------------------------------------------------------------------ finish
def _write_result(res):
    from pxrd_review import paths as P
    try:
        os.makedirs(P.cache_dir(), exist_ok=True)
        tmp = os.path.join(P.cache_dir(), RESULT + '.part')
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(res, f)
        os.replace(tmp, os.path.join(P.cache_dir(), RESULT))
    except OSError:
        pass


def last_result():
    """How the last finish ended ({'ok', 'was', 'to', 'error', 'when'}), or None."""
    from pxrd_review import paths as P
    try:
        with open(os.path.join(P.cache_dir(), RESULT), encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _registry_version(box, version):
    """An INSTALLED Windows copy is listed under Apps with its version: keep that line true. Only the entry whose
    folder this is; nothing else in the registry is read or written."""
    if os.name != 'nt':
        return
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INNO_KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
            where = str(winreg.QueryValueEx(k, 'InstallLocation')[0]).rstrip('\\/')
            if os.path.normcase(os.path.normpath(where)) != os.path.normcase(os.path.normpath(box)):
                return
            winreg.SetValueEx(k, 'DisplayVersion', 0, winreg.REG_SZ, version)
            winreg.SetValueEx(k, 'DisplayName', 0, winreg.REG_SZ, 'xl-eyes %s' % version)
    except OSError:
        pass


def swap(box, src, pairs, exe, version, ask=None, copy=None, recheck=None):
    """The exchange itself, in two parts. The slow one first: the new entries are COPIED beside the old ones (into NEW;
    the unpacked copy cannot be moved — it is the program running this), with nothing of the old copy touched. Then,
    entry by entry, the old one is moved into OLD and the new one into its place: two renames, so the time during
    which the folder holds no complete copy is as short as it can be made. The result is asked for its version.
    Returns '' — or the error, with the old entries back where they were."""
    ask = ask or ask_version; copy = copy or _copy
    old, new = os.path.join(box, OLD), os.path.join(box, NEW)
    moved, placed = [], []
    try:
        for d in (old, new):
            if not _clear(d):
                raise UpdateError('what an earlier update left could not be removed: %s' % d)
            os.mkdir(d)
        for s, d in pairs:
            if not os.path.lexists(os.path.join(src, s)):
                raise UpdateError('the new copy is missing %s' % s)
        for s, d in pairs:
            copy(os.path.join(src, s), os.path.join(new, d))
        # the copying took a while: anything opened from this folder meanwhile (a second click on the app) is running
        # from the files about to be moved — looked for AGAIN, at the last moment before the first of them moves
        still = recheck() if recheck else None
        if still:
            raise UpdateError('xl-eyes was opened again from this folder meanwhile (process %s)' % ', '.join(str(p) for p in still))
        for s, d in pairs:
            if os.path.lexists(os.path.join(box, d)):
                _retry(os.rename, os.path.join(box, d), os.path.join(old, d))
                moved.append(d)
            placed.append(d)
            _retry(os.rename, os.path.join(new, d), os.path.join(box, d))
        got = ask(os.path.join(box, exe))
        if got != version:
            raise UpdateError('the copy put in place answers %s, not %s' % (got or 'nothing', version))
    except Exception as ex:
        for d in placed:
            if d not in moved or os.path.lexists(os.path.join(old, d)):       # never clear an entry whose old one is not safely aside
                _clear(os.path.join(box, d))
        back = []
        for d in reversed(moved):
            try:
                _retry(os.rename, os.path.join(old, d), os.path.join(box, d), seconds=10.0)
            except OSError as ex2:
                back.append('%s (%s)' % (d, ex2))
        _clear(new)
        msg = str(ex) if isinstance(ex, UpdateError) else ('the files could not be exchanged (%s) — is another xl-eyes window open?' % ex)
        if back:
            return msg + ' — AND the old copy could not be put back: %s; it is in %s' % ('; '.join(back), old)
        _clear(old)
        return msg + (' — the old copy was put back' if moved else ' — the old copy was not touched')
    _clear(old); _clear(new)
    return ''


SECRET = ('PXRD_GUI_TOKEN', 'PXRD_GITHUB_TOKEN')


def _handover_file(env=None):
    from pxrd_review import paths as P
    home = (env or os.environ).get('PXRD_REVIEW_HOME')
    cache = os.path.join(os.path.abspath(os.path.expanduser(home)), '.cache') if home else P.cache_dir()
    return os.path.join(cache, HANDOVER)


def _hand_over(values, env=None):
    """What the reopened tool needs and no other account may read, in a file only the owner can open."""
    path = _handover_file(env)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _clear(path)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(values, f)
        return True
    except OSError:
        return False


def take_handover(fresh=300.0):
    """At the tool's start: the token an update left for it (read once, then gone). Only a file of this account's own,
    not a link, and recent; a setting already in the environment wins."""
    path = _handover_file()
    try:
        st = os.lstat(path)
        mine = os.name == 'nt' or st.st_uid == os.getuid()
        if not (mine and (st.st_mode & 0o170000) == 0o100000 and time.time() - st.st_mtime < fresh):
            return False
        with open(path, encoding='utf-8') as f:
            values = json.load(f)
    except (OSError, ValueError):
        return False
    finally:
        _clear(path)
    for k, v in (values.items() if isinstance(values, dict) else ()):
        if k in ('PXRD_GUI_TOKEN',) and isinstance(v, str) and k not in os.environ:
            os.environ[k] = v
    return True


def finder_launched():
    """Was this tool opened by macOS itself (the Finder, the Dock, `open`) and not typed in a terminal? Then it is an
    application to macOS — a Dock icon, its own entry under Privacy — and is reopened as one."""
    return sys.platform == 'darwin' and os.getppid() == 1


def _open_as_app(cmd, env=None):
    """The app opened through macOS (`open`), with the tool's own arguments and its PXRD_ settings (the port and the
    token of the open tab among them: an app opened this way is not given this process's environment). True when
    macOS took it. A tool started by this process directly would run, and answer the tab — but as nobody's
    application: no Dock icon, and its access to a folder asked about under the name of whatever started it."""
    exe = os.path.abspath(cmd[0])
    app = os.path.dirname(os.path.dirname(os.path.dirname(exe)))
    if not (app.lower().endswith('.app') and os.path.isdir(app) and os.path.exists('/usr/bin/open')):
        return False
    env = os.environ if env is None else env
    line = ['/usr/bin/open', '-n', '-g', app]                # a new instance (the old one has just gone), not brought to the front: the tab is
    for k in sorted(env):
        # a command line is readable by every account of the machine while it runs: the tab's token goes by a file
        # of the owner's alone (take_handover), and a GitHub token is not this tool's to pass on at all
        if k.startswith('PXRD_') and k not in SECRET:
            line += ['--env', '%s=%s' % (k, env[k])]
    if env.get('PXRD_GUI_TOKEN') and not _hand_over({'PXRD_GUI_TOKEN': env['PXRD_GUI_TOKEN']}, env):
        return False
    try:
        r = subprocess.run(line + ['--args'] + list(cmd[1:]), capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _open_again(cmd, cwd, as_app=False):
    """The tool, started as a double-click starts it: a console of its own on Windows; on macOS through `open` when it
    was an application to macOS before (`as_app`), else directly, with its log."""
    from pxrd_review import paths as P
    if as_app and sys.platform == 'darwin' and _open_as_app(cmd):
        return
    kw = {'cwd': cwd if cwd and os.path.isdir(cwd) else os.path.expanduser('~'), 'env': _fresh_env(), 'close_fds': True}
    out = None
    if os.name == 'nt':
        kw['creationflags'] = 0x00000010                     # CREATE_NEW_CONSOLE
    else:
        kw['start_new_session'] = True; kw['stdin'] = subprocess.DEVNULL
        try:
            path = os.path.join(P.data_home(), 'pxrd.log')
            if os.path.islink(path):
                os.unlink(path)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_APPEND | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            out = os.fdopen(fd, 'wb'); kw['stdout'] = kw['stderr'] = out
        except OSError:
            kw['stdout'] = kw['stderr'] = subprocess.DEVNULL
    try:
        subprocess.Popen(cmd, **kw)
    finally:
        if out:
            out.close()


def _listening(port):
    import socket
    try:
        with socket.create_connection(('127.0.0.1', int(port)), timeout=2):
            return True
    except (OSError, ValueError, TypeError):
        return False


def finish(box, src, pairs, exe, pid, version, was=None, relaunch=None, cwd=None, wait=90.0, as_app=False, linger=15.0):
    """Run by the NEW copy from where it was unpacked: wait for the old tool to close, exchange the files, open the tool
    again. Writes how it ended where the reopened tool reads it."""
    res = {'ok': False, 'was': was, 'to': version, 'error': None, 'when': time.strftime('%Y-%m-%d %H:%M:%S')}
    print('[update] %s: %s -> %s in %s' % (res['when'], was, version, box), flush=True)
    port = os.environ.get('PXRD_GUI_PORT') if relaunch else None
    if not _wait_gone(pid, wait):
        if port and not _listening(port):
            # the number still answers and nothing listens where the tool did: the tool has closed, and its number was
            # given to another process (Windows hands them out again at once). Waiting longer would reopen nothing.
            print('[update] process %s still answers, but nothing listens on port %s: the tool has closed' % (pid, port), flush=True)
        else:
            res['error'] = 'the tool did not close (process %s): nothing was changed' % pid
            print('[update] ' + res['error'], flush=True)
            _write_result(res)
            return res                                      # it is still open: there is nothing to open again
    target = os.path.join(box, exe)
    more, end = others(target), time.monotonic() + linger
    while more and time.monotonic() < end:                  # what the closed tool had started (a pdf worker inside one call, a rerun)
        time.sleep(0.5); more = others(target)              # ends with it, a moment later: waited for, not taken for a second window
    if more:
        res['error'] = ('another xl-eyes process is still running from this copy (process %s) — a second window, or work the closed one '
                        'had started: nothing was changed' % ', '.join(str(p) for p in more))
    else:
        res['error'] = swap(box, src, pairs, exe, version, recheck=lambda: others(target)) or None
    res['ok'] = not res['error']
    if res['ok']:
        _registry_version(box, version)
    print('[update] ' + ('done' if res['ok'] else res['error']), flush=True)
    _write_result(res)
    if relaunch:
        try:
            _open_again(relaunch, cwd, as_app)
        except OSError as ex:
            print('[update] the tool could not be opened again: %s' % ex, flush=True)
    return res


def finish_main(a):
    """`update --finish …` — only for a copy that IS the staged one: it runs from the stage folder of the container it
    is told to replace, and replaces nothing else."""
    from pxrd_review import paths as P
    if not P.frozen():
        print('pxrd update --finish is a step of a packaged build\'s update; nothing to do here', file=sys.stderr)
        return 2
    try:
        pairs = json.loads(a.pairs); relaunch = json.loads(a.relaunch) if a.relaunch else None
        box = os.path.abspath(a.container); src = os.path.abspath(a.src)
        canon = lambda p: os.path.normcase(os.path.realpath(p))            # one spelling of a path: links, short names, case
        stage_dir = canon(os.path.join(box, STAGE)) + os.sep
        plain = lambda n: isinstance(n, str) and n and n not in ('.', '..') and not any(c in n for c in '/\\') and not n.startswith('.')
        ok = (isinstance(pairs, list) and pairs and all(isinstance(p, list) and len(p) == 2 and plain(p[0]) and plain(p[1]) for p in pairs)
              # the stage is a FOLDER of this container (a link there would make any copy 'the staged one'), the entries
              # are the build's own — the app under whatever name it has, or the exe and what came with it under their
              # own names — and the executable asked for its version afterwards is inside one of them
              and not os.path.islink(os.path.join(box, STAGE)) and os.path.isdir(os.path.join(box, STAGE))
              and (all(p[0] == APP and p[1].lower().endswith('.app') for p in pairs) and len(pairs) == 1 if sys.platform == 'darwin'
                   else all(p[0] == p[1] for p in pairs) and EXE in [p[0] for p in pairs])
              and all(os.path.lexists(os.path.join(src, p[0])) for p in pairs)
              and a.exe.replace('\\', '/').split('/')[0] in [p[1] for p in pairs]
              and (canon(src) + os.sep).startswith(stage_dir)
              and canon(sys.executable).startswith(canon(src) + os.sep)
              and (relaunch is None or (isinstance(relaunch, list) and relaunch and all(isinstance(x, str) for x in relaunch)
                                        and canon(relaunch[0]) == canon(os.path.join(box, a.exe))))
              and not os.path.isabs(a.exe) and '..' not in a.exe.replace('\\', '/').split('/') and int(a.pid) > 0)
    except (TypeError, ValueError):
        ok = False
    if not ok:
        print('pxrd update --finish: not the finish step of an update prepared here', file=sys.stderr)
        return 2
    res = finish(box, src, pairs, a.exe, int(a.pid), a.version, was=a.was, relaunch=relaunch, cwd=a.cwd, as_app=bool(a.as_app))
    return 0 if res['ok'] else 1


# ------------------------------------------------------------------ sweep
def sweep(delay=5.0, tries=4):
    """At the tool's start: remove what an update left beside this copy (the unpacked build, the old copy). In a thread,
    a little later and more than once — on Windows the finish step is still closing when the tool comes up."""
    from pxrd_review import paths as P
    lay = layout() if P.frozen() else None
    if not lay:
        return None
    box = lay['container']
    def work():
        for _ in range(tries):
            time.sleep(delay)
            left = False
            if stager_alive(os.path.join(box, STAGE)):      # an update is at work here: its unpacked copy, the copy it is
                left = True; continue                       # putting in place and the old one it keeps to go back to are all its
            for name in (STAGE, NEW, OLD):
                p = os.path.join(box, name)
                if not os.path.lexists(p):
                    continue
                left = not _clear(p) or left
            if not left:
                return
    import threading
    t = threading.Thread(target=work, daemon=True); t.start()
    return t
