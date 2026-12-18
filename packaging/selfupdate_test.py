#!/usr/bin/env python3
"""Does a packaged build replace itself?  Run by the build's own Python on the file a reviewer downloads:

    python packaging/selfupdate_test.py dist/out/xl-eyes-<v>-macos-arm64.dmg        (or …-windows-x64.zip)
    python packaging/selfupdate_test.py <this build> --live [--from <an older build>]   after the files are on the release

The download is installed in a scratch folder the way a reviewer installs it (the app copied out of the image, the zip
unzipped), in a folder with a space in its name, beside files that are not the tool's. Then, with the real frozen tool:

  refused    `update --from-file` without the SHA-256, and with a wrong one: nothing is changed, nothing is left behind
  replaced   `update --from-file <the same build> --sha256 <its hash>`: the copy is exchanged for the unpacked one (its
             executable is a new file), the files beside it are as they were, the new copy passes `selftest`, and the
             result is written where the tool reads it
  reopened   the finish step alone, as the window's Update now ends: a window is open on a port with a token, it closes,
             the new copy takes its place — and the tool answers again on the SAME port with the SAME token, says how the
             update ended, and removes what the update left beside it

--live does it against GitHub, as a reviewer's copy will: `update --pre --force` (the download, the published SHA-256,
the swap), and with --from an OLDER build the window's own Update now, from that version to this one.
A line that passes says what was seen; any FAIL exits 1.
"""
import hashlib, http.client, http.cookiejar, json, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from pxrd_review import selfupdate as S                       # noqa: E402  (the names and the unpacking are the tool's own)

FAILS = []
WIN = os.name == 'nt'


def line(ok, name, detail=''):
    print('  %s  %s%s' % ('ok  ' if ok else 'FAIL', name, (' — ' + str(detail)) if detail else ''), flush=True)
    if not ok:
        FAILS.append(name)
    return ok


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def install(artifact, box):
    """As a reviewer does it. Returns (the copy's own folder, its executable)."""
    os.makedirs(box)
    if artifact.lower().endswith('.zip'):
        with zipfile.ZipFile(artifact) as z:
            z.extractall(box)
        top = [d for d in os.listdir(box) if os.path.isfile(os.path.join(box, d, S.EXE))][0]
        return os.path.join(box, top), os.path.join(box, top, S.EXE)
    mnt = tempfile.mkdtemp(prefix='image-')
    subprocess.run(['hdiutil', 'attach', artifact, '-nobrowse', '-readonly', '-noautoopen', '-mountpoint', mnt], check=True, capture_output=True)
    try:
        subprocess.run(['ditto', os.path.join(mnt, S.APP), os.path.join(box, S.APP)], check=True)
    finally:
        subprocess.run(['hdiutil', 'detach', mnt, '-force'], capture_output=True)
    return box, os.path.join(box, S.APP, 'Contents', 'MacOS', 'xl-eyes')


def run(exe, args, env, timeout=600):          # well under the job's own limit: a child that hangs is reported, with what it printed
    return subprocess.run([exe] + args, capture_output=True, text=True, encoding='utf-8', errors='replace', env=env, timeout=timeout, stdin=subprocess.DEVNULL)


def version_of(exe, env):
    r = run(exe, ['manifest'], env)
    try:
        return json.loads(r.stdout)['version']
    except (ValueError, KeyError):
        return None


def result(home, wait=300):
    """How the finish step ended (it runs after the command that started it has returned)."""
    path = os.path.join(home, '.cache', S.RESULT)
    end = time.time() + wait
    while True:
        try:
            with open(path, encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            if time.time() >= end:
                return None
            time.sleep(0.5)


def what_was_logged(*homes):
    """After a FAIL: what the tool and the finish step themselves wrote — the reason is there, not in this script."""
    for home in homes:
        for rel in (os.path.join('.cache', 'update.log'), os.path.join('.cache', S.RESULT), 'pxrd.log'):
            p = os.path.join(home, rel)
            try:
                with open(p, encoding='utf-8', errors='replace') as f:
                    text = f.read()[-2500:]
            except OSError:
                continue
            print('      ---- %s\n%s' % (p, ''.join('      | ' + ln + '\n' for ln in text.splitlines())), flush=True)


def identity(exe):
    st = os.stat(exe)
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def stop_all(exe):
    """Every process of this executable (the window that was reopened is not this script's child)."""
    if WIN:
        ps = "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -eq '%s' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" % exe.replace("'", "''")
        subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, timeout=180)
    else:
        subprocess.run(['pkill', '-9', '-f', re.escape(exe)], capture_output=True)
    time.sleep(1.5)


def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close()
    return p


class Page:
    """The open tab: it has the token, and keeps asking the same port."""
    def __init__(self, port, token):
        self.port, self.token = port, token
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def get(self, path, wait=0, method='GET'):
        end = time.time() + wait
        while True:
            try:
                self.op.open('http://127.0.0.1:%d/?t=%s' % (self.port, self.token), timeout=30).read()      # the token -> the cookie
                req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.port, path), method=method, data=b'' if method == 'POST' else None,
                                             headers={'Origin': 'http://127.0.0.1:%d' % self.port})
                with self.op.open(req, timeout=60) as r:
                    return r.status, json.loads(r.read().decode('utf-8'))
            except urllib.error.HTTPError as ex:
                return ex.code, {}
            except (OSError, ValueError, http.client.HTTPException):
                # … HTTPException: the tool closes for its update while it is answering (an answer cut short is no answer)
                if time.time() > end:
                    return None, {}
                time.sleep(0.5)


def start_window(exe, folder, port, token, env):
    p = subprocess.Popen([exe, 'gui', folder, '--no-browser', '--no-auto-exit', '--port', str(port)], env=dict(env, PXRD_GUI_TOKEN=token),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    return p


def beside(root, lay_entry):
    """Files in the copy's folder that are NOT the tool's: they must come through an update untouched."""
    files = {'keep me.txt': 'a file of the reviewer\'s'}
    if not lay_entry:                                        # Windows: an installed copy has these in its folder
        files.update({'unins000.exe': 'the uninstaller', 'unins000.dat': 'its log', 'READ ME.txt': 'the installed read-me'})
    for n, t in files.items():
        with open(os.path.join(root, n), 'w') as f:
            f.write(t)
    return files


def check_beside(root, files):
    got = {}
    for n in files:
        try:
            with open(os.path.join(root, n)) as f:
                got[n] = f.read()
        except OSError:
            got[n] = None
    return got == files, got


def offline(artifact, tmp):
    home = os.path.join(tmp, 'home'); os.makedirs(home)
    env = dict(os.environ, PXRD_REVIEW_HOME=home, PXRD_NO_UPDATE_CHECK='1', PYTHONUTF8='1')
    env.pop('PXRD_GUI_TOKEN', None); env.pop('PXRD_GUI_PORT', None)
    box = os.path.join(tmp, 'Apps here')
    root, exe = install(artifact, box)
    lay = S.layout(exe)
    files = beside(root if not lay['entry'] else box, lay['entry'])
    keep_root = root if not lay['entry'] else box
    v = version_of(exe, env)
    line(bool(v), 'the installed copy answers', v)
    if not lay['entry']:
        with open(os.path.join(root, '_internal', 'OLD-COPY.txt'), 'w') as f:
            f.write('only the old copy has this')
    was = identity(exe); digest = sha(artifact)
    stage_dir, old_dir = os.path.join(lay['container'], S.STAGE), os.path.join(lay['container'], S.OLD)
    try:
        return _offline(artifact, tmp, home, env, box, root, exe, lay, files, keep_root, v, was, digest, stage_dir, old_dir)
    finally:
        if FAILS:
            what_was_logged(home)
        stop_all(exe)                                        # a window this script started does not outlive it (nor its scratch folder)


def _offline(artifact, tmp, home, env, box, root, exe, lay, files, keep_root, v, was, digest, stage_dir, old_dir):

    print('refused:', flush=True)
    r = run(exe, ['update', '--from-file', artifact], env)
    line(r.returncode == 2 and '--sha256' in r.stdout, 'no SHA-256, no update', (r.stdout + r.stderr).strip()[-160:])
    r = run(exe, ['update', '--from-file', artifact, '--sha256', '0' * 64], env)
    line(r.returncode == 3 and 'NOT updated' in r.stdout, 'a file that is not the one named by the hash is refused', (r.stdout + r.stderr).strip()[-200:])
    time.sleep(2)
    line(identity(exe) == was and not os.path.exists(stage_dir) and not os.path.exists(os.path.join(home, '.cache', S.RESULT)),
         'and nothing was changed or left behind', sorted(os.listdir(lay['container'])))

    print('replaced:', flush=True)
    t0 = time.time()
    r = run(exe, ['update', '--from-file', artifact, '--sha256', digest], env)
    line(r.returncode == 0 and 'takes this one' in r.stdout, 'update --from-file: downloaded copy checked, unpacked, tested', (r.stdout + r.stderr).strip()[-300:])
    res = result(home)
    line(bool(res and res.get('ok') and res.get('to') == v and res.get('was') == v), 'the finish step exchanged the copies', '%s (%.0f s)' % (res, time.time() - t0))
    line(os.path.isfile(exe) and identity(exe) != was, 'the executable is a new file')
    if not lay['entry']:
        line(not os.path.exists(os.path.join(root, '_internal', 'OLD-COPY.txt')), 'the old _internal is gone whole (a file only it had is not there)')
    ok, got = check_beside(keep_root, files)
    line(ok, 'the files beside the tool are as they were', got if not ok else ', '.join(sorted(files)))
    line(not os.path.exists(old_dir), 'the old copy was removed')
    line(version_of(exe, env) == v, 'the new copy answers', v)
    r = run(exe, ['selftest'], env)
    line(r.returncode == 0 and 'all passed' in r.stdout, 'and passes selftest where it now is', (r.stdout + r.stderr).strip()[-300:] if r.returncode else '')
    if sys.platform == 'darwin':
        c = subprocess.run(['codesign', '--verify', '--deep', '--strict', os.path.join(box, S.APP)], capture_output=True, text=True)
        line(c.returncode == 0, 'its signature still verifies', c.stderr.strip()[-200:])

    print('reopened:', flush=True)
    # the end of the window's Update now, alone: a staged copy, a window open on a port with a token, and the finish step
    batch = os.path.join(tmp, 'a batch'); os.makedirs(batch)
    port, token = free_port(), 'tok-%d' % os.getpid()
    win = start_window(exe, batch, port, token, env)
    page = Page(port, token)
    code, ver = page.get('/api/version', wait=240)
    line(code == 200 and ver.get('installed') == v and ver.get('frozen') is True, 'the window is open', '%s %s' % (code, {k: ver.get(k) for k in ('installed', 'frozen', 'in_place', 'why_not')}))
    line(ver.get('in_place') is True and (ver.get('last') or {}).get('ok') is True, 'it says it can update itself here, and that the last update went through',
         {k: ver.get(k) for k in ('in_place', 'why_not', 'last')})
    S._clear(stage_dir); os.mkdir(stage_dir)
    with open(os.path.join(stage_dir, S.LOCK), 'w') as f:    # as stage() marks it: in use — the open window's sweep leaves it
        f.write(str(os.getpid()))
    src = S.unpack(artifact, stage_dir)
    new_exe = os.path.join(src, S.APP, 'Contents', 'MacOS', 'xl-eyes') if lay['entry'] else os.path.join(src, S.EXE)
    pairs = [[S.APP, lay['entry']]] if lay['entry'] else [['_internal', '_internal'], [S.EXE, S.EXE]]
    relaunch = [exe, '-m', 'pxrd_review.gui.review_gui', batch, '--port', str(port), '--no-browser', '--no-auto-exit']
    was = identity(exe)
    S._clear(os.path.join(home, '.cache', S.RESULT))
    helper = subprocess.Popen([new_exe, 'update', '--finish', '--container', lay['container'], '--src', src, '--pairs', json.dumps(pairs), '--exe', lay['exe'],
                               '--pid', str(win.pid), '--version', v, '--was', v, '--relaunch', json.dumps(relaunch), '--cwd', tmp]
                              + (['--as-app'] if sys.platform == 'darwin' else []),      # as for a tool the Finder opened: reopened through macOS
                              env=dict(env, PXRD_GUI_TOKEN=token, PXRD_GUI_PORT=str(port), PYINSTALLER_RESET_ENVIRONMENT='1'),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace')
    with open(os.path.join(stage_dir, S.LOCK), 'w') as f:    # as launch_finish hands it on
        f.write(str(helper.pid))
    time.sleep(25)                                           # longer than the open window's sweep keeps trying
    line(identity(exe) == was and helper.poll() is None and os.path.isfile(new_exe), 'while the window is open the finish step waits, and nothing is touched — the unpacked copy neither')
    win.kill(); win.wait(60)                                 # the tool closes (os._exit after Update now)
    try:
        out, _ = helper.communicate(timeout=600)
    except subprocess.TimeoutExpired:
        helper.kill(); out = 'the finish step did not end'
    res = result(home, wait=30)
    line(helper.returncode == 0 and bool(res and res.get('ok')), 'the window closed and the copies were exchanged', (out or '').strip()[-300:])
    line(os.path.isfile(exe) and identity(exe) != was, 'the executable is a new file')
    code, ver = Page(port, token).get('/api/version', wait=240)
    line(code == 200 and ver.get('installed') == v, 'the tool answers again on the same port, with the same token', '%s %s' % (code, ver.get('installed')))
    line((ver.get('last') or {}).get('ok') is True and (ver.get('last') or {}).get('to') == v, 'and says how the update ended', ver.get('last'))
    code, st = Page(port, 'not-the-token').get('/api/version', wait=5)
    line(code == 403, 'another token is still refused', code)
    if sys.platform == 'darwin':
        # reopened THROUGH macOS, as the Finder opens it: an application again (a Dock icon, its own name under Privacy) —
        # a tool the finish step started directly answers the tab just the same, and is nobody's application
        ls = subprocess.run(['lsappinfo', 'list'], capture_output=True, text=True).stdout
        app = os.path.realpath(os.path.join(box, S.APP))
        mine = [e for e in re.split(r'(?m)^\s*\d+\) ', ls)                      # one entry per application: '12) "name" ASN:…'
                if (re.search(r'bundle path="([^"]*)"', e) and os.path.realpath(re.search(r'bundle path="([^"]*)"', e).group(1)) == app)]
        line(len(mine) == 1 and 'type="Foreground"' in mine[0] and 'bundleID="io.github.toldxls.xl-eyes"' in mine[0],
             'macOS has the reopened tool as an application', ' '.join(mine[0].split())[:170] if mine else 'not in its list of applications')
    end = time.time() + 90
    while time.time() < end and (os.path.exists(stage_dir) or os.path.exists(old_dir)):
        time.sleep(1)
    line(not os.path.exists(stage_dir) and not os.path.exists(old_dir), 'what the update left beside the copy was removed at the start', sorted(os.listdir(lay['container'])))
    ok, got = check_beside(keep_root, files)
    line(ok, 'the files beside the tool are still as they were', got if not ok else '')
    return exe


def live(artifact, older, tmp):
    """Against GitHub: the release this build belongs to must already carry its files."""
    home = os.path.join(tmp, 'home-live'); os.makedirs(home)
    env = dict(os.environ, PXRD_REVIEW_HOME=home, PYTHONUTF8='1')
    for k in ('PXRD_NO_UPDATE_CHECK', 'PXRD_GUI_TOKEN', 'PXRD_GUI_PORT'):
        env.pop(k, None)
    this_box = os.path.join(tmp, 'this build'); _, this_exe = install(artifact, this_box)
    try:
        _live(artifact, older, tmp, home, env, this_exe)
    finally:
        if FAILS:
            what_was_logged(home)
        stop_all(this_exe)


def _live(artifact, older, tmp, home, env, this_exe):
    want = version_of(this_exe, env)
    print('from GitHub (%s):' % want, flush=True)
    was = identity(this_exe)
    for attempt in range(3):                                 # (a hiccup of the network; a refusal for lack of a token would not pass with waiting)
        r = run(this_exe, ['update', '--pre', '--force'], env)
        if 'could not reach GitHub' not in r.stdout:
            break
        time.sleep(20)
    line(r.returncode == 0 and 'takes this one' in r.stdout, 'update --pre --force: the release\'s build downloaded, its published SHA-256 matched, tested',
         (r.stdout + r.stderr).strip()[-400:])
    res = result(home)
    line(bool(res and res.get('ok') and res.get('to') == want), 'and put in place', res)
    line(os.path.isfile(this_exe) and identity(this_exe) != was and version_of(this_exe, env) == want, 'the copy is a new file and answers %s' % want)
    if not older:
        return
    print('the window\'s Update now, from an older build:', flush=True)
    home2 = os.path.join(tmp, 'home-older'); os.makedirs(home2)
    env2 = dict(env, PXRD_REVIEW_HOME=home2, PXRD_UPDATE_PRE='1')
    _, exe = install(older, os.path.join(tmp, 'older build'))
    try:
        _update_now(exe, env2, home2, tmp, want)
    finally:
        if FAILS:
            what_was_logged(home2)
        stop_all(exe)


def _update_now(exe, env2, home2, tmp, want):
    import threading
    old_v = version_of(exe, env2)
    batch = os.path.join(tmp, 'batch live'); os.makedirs(batch)
    port, token = free_port(), 'live-%d' % os.getpid()
    win = start_window(exe, batch, port, token, env2)
    page = Page(port, token)
    ver = {}
    end = time.time() + 300
    while time.time() < end and win.poll() is None:          # the copy asks GitHub once per start: its answer, whatever it is, ends the wait
        code, ver = page.get('/api/version', wait=60)
        if ver.get('status') in ('done', 'disabled'):
            break
        time.sleep(2)
    resv = ver.get('result') or {}
    # an older build here can send the token it is given: "rate limit exceeded" means the token was not sent or not taken
    sees = line(win.poll() is None and ver.get('installed') == old_v and resv.get('newer') and resv.get('newest') == want and ver.get('in_place') is True,
                'the older copy (%s) sees %s and can update itself' % (old_v, want),
                {k: resv.get(k) for k in ('newest', 'newer', 'update_name', 'error')} if win.poll() is None else 'the window ended with %s' % win.poll())
    if not sees:
        return                                               # nothing to update to: said (a FAIL), and not waited on
    code, r = page.get('/api/update', method='POST')
    line(code == 200 and r.get('ok'), 'Update now is accepted', r)
    # whoever starts the tool collects it when it ends — the Finder, a shell: at once. This script is that parent here.
    threading.Thread(target=win.wait, daemon=True).start()
    end = time.time() + 420; now = None; last = {}
    while time.time() < end:
        code, st = page.get('/api/update/status', wait=0)
        if st.get('state') == 'failed':
            last = st; break
        said = result(home2, wait=0)                          # the finish step's own word: a failure is known the moment it is written,
        if said and not said.get('ok'):                      # not when this script's patience ends (it once waited a quarter of an hour)
            last = {'log': 'the finish step: %s' % said.get('error')}; break
        code, ver = page.get('/api/version', wait=0)
        now = ver.get('installed')
        if now == want:
            break
        time.sleep(2)
    line(now == want, 'the tool came back on the same port as %s' % want, last.get('log') or now)
    try:
        win.wait(30)
    except subprocess.TimeoutExpired:
        pass
    line(win.poll() is not None, 'and the old process is gone')
    line((ver.get('last') or {}).get('ok') is True and (ver.get('last') or {}).get('was') == old_v, 'it says the update went through', ver.get('last'))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if not args or not os.path.isfile(args[0]):
        sys.exit(__doc__)
    artifact = os.path.abspath(args[0])
    older = None
    if '--from' in sys.argv:
        older = os.path.abspath(sys.argv[sys.argv.index('--from') + 1]); args = [a for a in args if os.path.abspath(a) != older]
    tmp = tempfile.mkdtemp(prefix='xl-eyes update ')
    print('self-update: %s\nscratch: %s' % (artifact, tmp), flush=True)
    try:
        if '--live' in sys.argv:
            live(artifact, older, tmp)
        else:
            offline(artifact, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n%s' % ('all passed' if not FAILS else 'FAILED: ' + '; '.join(FAILS)), flush=True)
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
