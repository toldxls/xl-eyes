#!/usr/bin/env python3
"""
update — is a newer pxrd-review on GitHub, and install it.

    pxrd update              # pip install --upgrade from the main branch (the INSTALL.md one-liner)
    pxrd update --check      # only say whether something newer exists
    pxrd update --release    # the latest GitHub release's wheel instead, hash-verified by pip

The GUI's version chip (top right) runs check() once per session in a background thread and turns
amber when GitHub has a newer version; its tooltip carries the command above. The check sends
nothing but two anonymous GETs (the version file on main, the latest-release record); it gives up
after a few seconds when offline, and PXRD_NO_UPDATE_CHECK=1 turns it off altogether.

Why main and not only the releases: the recommended install line pulls main.zip, so "newest" is
whatever main holds; the releases page lags it (and carries the hash-pinned wheel for those who
want pip to verify the download).

A PACKAGED build (the frozen pxrd.exe / pxrd-review.app, `paths.frozen()`) has no pip and cannot rewrite
itself: it is replaced, not upgraded. There "newest" is the latest RELEASE alone (main has no download
to offer), nothing is ever installed from here, and the chip, the panel and `pxrd update` name the
download for this platform (`bundle`) or the release page.
"""
import os, re, sys, json, time, argparse, threading, subprocess, urllib.request

REPO = 'toldxls/xl-eyes'
MAIN_ZIP = 'https://github.com/%s/archive/refs/heads/main.zip' % REPO
MAIN_INIT = 'https://raw.githubusercontent.com/%s/main/pxrd_review/__init__.py' % REPO
RELEASES_URL = 'https://github.com/%s/releases/latest' % REPO
RELEASE_API = 'https://api.github.com/repos/%s/releases/latest' % REPO
TIMEOUT = 5.0

def installed():
    from pxrd_review import __version__
    return __version__

def frozen():
    from pxrd_review import paths as P
    return P.frozen()

def bundle_suffixes(platform=None, machine=None):
    """How a release names the packaged build for this machine (packaging/README.md), preferred first."""
    import platform as _pf
    platform = platform or sys.platform
    if platform == 'win32':
        return ('-windows-x64-setup.exe', '-windows-x64.zip')
    if platform == 'darwin':
        return ('-macos-%s.dmg' % ('arm64' if (machine or _pf.machine()) == 'arm64' else 'x86_64'),)
    return ()

def vtuple(v):
    """'v0.3.4' -> (0, 3, 4); '0.5.1+dirty' -> (0, 5, 1); '' -> ()"""
    return tuple(int(x) for x in re.findall(r'\d+', (v or '').split('+')[0]))

def newer(a, b):
    """True when version a is newer than version b."""
    return vtuple(a) > vtuple(b)

def _ssl_context():
    """macOS python.org builds often ship without CA certs: use certifi's bundle when it is there
    (it is in requirements.txt), else the interpreter's default. Verification is never turned off
    here — this is the channel the tool's own code arrives through."""
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()

def _get(url, timeout=TIMEOUT):
    req = urllib.request.Request(url, headers={'User-Agent': 'pxrd-review/%s' % installed(), 'Accept': '*/*'})
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
        return r.read().decode('utf-8', 'replace')

def parse_init(text):
    m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', text or '')
    return m.group(1) if m else None

def check(fetch=_get):
    """What GitHub holds vs what is installed. Never raises: an unreachable network leaves the
    fields None and `error` set."""
    out = {'installed': installed(), 'main': None, 'release': None, 'release_url': RELEASES_URL,
           'wheel': None, 'wheel_name': None, 'sha256': None, 'bundle': None, 'bundle_name': None,
           'newest': None, 'newer': False, 'error': None}
    errors = []
    try:
        out['main'] = parse_init(fetch(MAIN_INIT))
    except Exception as ex:
        errors.append('main: %s' % ex)
    try:
        j = json.loads(fetch(RELEASE_API))
        out['release'] = (j.get('tag_name') or '').lstrip('vV') or None
        out['release_url'] = j.get('html_url') or RELEASES_URL
        assets = j.get('assets') or []
        whl = next((a for a in assets if str(a.get('name', '')).endswith('.whl')), None)
        sums = next((a for a in assets if 'sha256' in str(a.get('name', '')).lower()), None)
        for suffix in bundle_suffixes():
            b = next((a for a in assets if str(a.get('name', '')).endswith(suffix) and a.get('browser_download_url')), None)
            if b:
                out['bundle'] = b['browser_download_url']; out['bundle_name'] = b['name']
                break
        if whl:
            out['wheel'] = whl.get('browser_download_url'); out['wheel_name'] = whl.get('name')
            if sums and sums.get('browser_download_url'):
                m = re.search(r'([0-9a-fA-F]{64})\s+\*?' + re.escape(whl['name']), fetch(sums['browser_download_url']))
                if m:
                    out['sha256'] = m.group(1).lower()
    except Exception as ex:
        errors.append('release: %s' % ex)
    # a packaged build is replaced by a release's download: main, which has none, is not "newer" for it
    cands = [v for v in ((out['release'],) if frozen() else (out['main'], out['release'])) if v]
    if cands:
        out['newest'] = max(cands, key=vtuple)
        out['newer'] = newer(out['newest'], out['installed'])
    if errors and not cands:
        out['error'] = '; '.join(errors)
    return out

def pip_command(source='main', info=None):
    """The pip command that upgrades: main.zip (version-less, what INSTALL.md recommends), or the
    latest release's wheel with its sha256 so pip verifies the download."""
    url = MAIN_ZIP
    if source == 'release' and info and info.get('wheel'):
        url = info['wheel'] + ('#sha256=' + info['sha256'] if info.get('sha256') else '')
    return [sys.executable, '-m', 'pip', 'install', '--upgrade', url]

def disabled():
    return os.environ.get('PXRD_NO_UPDATE_CHECK') == '1'

def checkout():
    """The git checkout this pxrd_review is imported from (an editable install or the ./pxrd
    shim), else None. A pip install of main.zip would replace that live link with a plain copy —
    the wrong thing for a developer's machine — so `pxrd update` runs git pull there instead."""
    import pxrd_review
    root = os.path.dirname(os.path.dirname(os.path.abspath(pxrd_review.__file__)))
    # `.git` is a directory in a clone and a FILE in a git worktree (it names the gitdir); both are
    # live checkouts that `git pull` serves and a pip install would wrongly paper over.
    return root if os.path.exists(os.path.join(root, '.git')) and os.path.exists(os.path.join(root, 'pyproject.toml')) else None

def head(co):
    """The checkout's HEAD commit, or None. A pull that leaves it where it was installed nothing,
    so there is nothing to restart for."""
    try:
        p = subprocess.run(['git', '-C', co, 'rev-parse', 'HEAD'], capture_output=True, text=True)
        return p.stdout.strip() or None if p.returncode == 0 else None
    except OSError:
        return None

# ------------------------------------------------------------------ the GUI's background check
_state = {'status': 'idle', 'result': None}
_lock = threading.Lock()

def start():
    """Kick the check once per process (a daemon thread); status() reports it."""
    with _lock:
        if _state['status'] != 'idle':
            return
        if disabled():
            _state['status'] = 'disabled'; return
        _state['status'] = 'pending'
    def run():
        res = check()
        with _lock:
            _state['result'] = res; _state['status'] = 'done'
    threading.Thread(target=run, daemon=True).start()

def by_hand(co=None, source='main', info=None):
    """The upgrade as one line to paste into a terminal: `git pull` for a checkout, else pip under the name `python`
    (the interpreter's own path means nothing typed elsewhere), the address quoted — a release wheel's carries a '#'."""
    if co:
        return 'git -C "%s" pull --ff-only' % co
    cmd = pip_command(source, info)
    return 'python %s "%s"' % (' '.join(cmd[1:-1]), cmd[-1])

def status():
    co = checkout()
    with _lock:
        if frozen():
            # nothing to run: the newer copy is downloaded (the page links it) and this one replaced
            return {'status': _state['status'], 'installed': installed(), 'result': _state['result'], 'checkout': None,
                    'frozen': True, 'command': RELEASES_URL, 'pip': RELEASES_URL, 'releases_url': RELEASES_URL}
        return {'status': _state['status'], 'installed': installed(), 'result': _state['result'], 'checkout': co,
                'command': 'pxrd update',
                'pip': by_hand(co),
                'releases_url': RELEASES_URL}

# ------------------------------------------------------------------ the GUI's "Update now"
_run = {'state': 'idle', 'log': '', 'rc': None, 'how': None}
_run_lock = threading.Lock()

def run_status():
    with _run_lock:
        return dict(_run)

def gui_update(gui_argv, env_extra):
    """Update from the GUI and restart it. gui_argv: the server's own arguments (folder, flags);
    env_extra: the token and port the relaunched server must reuse so the open tab reconnects.
    Returns at once; the page polls run_status(). A checkout is pulled; a pip install is upgraded
    from main. POSIX: the server process execs itself afterwards. Windows: the pxrd launcher (our
    parent) locks its own exe, so a helper waits for the tool to exit, runs pip, then reopens it."""
    with _run_lock:
        if _run['state'] in ('running', 'restarting'):
            return dict(_run)
        if frozen():
            # never pip, never a restart: the exe would be asked to run `-m pip`, refuse, and leave the tool closed
            _run.update(state='failed', rc=1, how='download',
                        log='This is a packaged build: it is replaced, not upgraded in place. Download the newer one: %s' % RELEASES_URL)
            return dict(_run)
        _run.update(state='running', log='', rc=None, how=None)
    def work():
        co = checkout()
        relaunch = [sys.executable, '-m', 'pxrd_review.gui.review_gui'] + list(gui_argv)
        if '--no-browser' not in relaunch:
            relaunch.append('--no-browser')                   # the open tab reloads; no second tab
        cmd, how = (['git', '-C', co, 'pull', '--ff-only'], 'git pull') if co else (pip_command(), 'pip')
        before = head(co) if co else None
        q = lambda c: '"%s"' % c if ' ' in c else c
        if os.name == 'nt' and not co:
            from pxrd_review import paths as P
            os.makedirs(P.cache_dir(), exist_ok=True)
            script = os.path.join(P.cache_dir(), 'update_and_restart.cmd')
            pid = os.getpid()
            lines = ['@echo off', 'title pxrd update', 'echo Waiting for the tool to close ...', 'timeout /t 3 >nul', ':wait',
                     'tasklist /FI "PID eq %d" 2>NUL | find "%d" >NUL && (timeout /t 1 >nul & goto wait)' % (pid, pid),
                     'echo Installing ...', ' '.join(q(c) for c in cmd),
                     'if errorlevel 1 (echo. & echo The update FAILED - close this window and start the tool again. & pause & exit /b 1)']
            lines += ['set %s=%s' % (k, v) for k, v in env_extra.items()]
            lines += ['echo Starting the tool ...', ' '.join(q(c) for c in relaunch)]
            with open(script, 'w', encoding='utf-8') as f:
                f.write('\r\n'.join(lines) + '\r\n')
            subprocess.Popen(['cmd', '/c', 'start', '"pxrd update"', '/min', script], close_fds=True)
            with _run_lock:
                _run.update(state='restarting', how=how, rc=0,
                            log='pip runs in a separate window once the tool has closed; the tool then reopens by itself.')
            threading.Timer(2.0, lambda: os._exit(0)).start()
            return
        try:
            p = subprocess.run(cmd, capture_output=True, text=True)
            log, rc = (p.stdout + p.stderr)[-4000:], p.returncode
        except OSError as ex:
            log, rc = str(ex), 127
        if rc != 0:
            with _run_lock:
                _run.update(state='failed', rc=rc, log=log, how=how)
            return
        if co and before and head(co) == before:
            # the pull changed nothing: the running code IS the current code — no restart
            with _run_lock:
                _run.update(state='current', rc=0, how=how, log=log.strip() or 'Already up to date.')
            return
        # restart: never exec from this (threaded) process — a detached helper waits for it to
        # exit, which frees the port, then starts a fresh server with the same token and port
        pid = os.getpid()
        script = ('while kill -0 %d 2>/dev/null; do sleep 0.5; done; exec %s'
                  % (pid, ' '.join("'%s'" % c.replace("'", "'\\''") for c in relaunch)))
        env = dict(os.environ); env.update(env_extra)
        try:
            subprocess.Popen(['/bin/sh', '-c', script], env=env, start_new_session=True, close_fds=True)
        except OSError as ex:
            with _run_lock:
                _run.update(state='failed', rc=1, log=log + '\ncould not start the relaunch helper: %s' % ex, how=how)
            return
        with _run_lock:
            _run.update(state='restarting', rc=0, log=log, how=how)
        time.sleep(2.0)                                       # let the page read 'restarting'
        os._exit(0)
    threading.Thread(target=work, daemon=True).start()
    return run_status()

# ------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(prog='pxrd update', description=__doc__.split('\n\n')[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true', help='only report; install nothing')
    ap.add_argument('--release', action='store_true', help="install the latest GitHub release's wheel (hash-verified) instead of main")
    ap.add_argument('--force', action='store_true', help='install even when nothing newer exists; on a source checkout, pip-install a copy instead of git pull')
    a = ap.parse_args(argv)
    info = check()
    co = checkout()
    print('installed: pxrd-review %s%s' % (info['installed'], (' (running from the source checkout %s)' % co) if co
                                             else ' (a packaged build)' if frozen() else ''))
    if info['error']:
        print('could not reach GitHub (%s)\ncheck by hand: %s' % (info['error'], RELEASES_URL))
        return 2
    print('on GitHub: main %s, latest release %s' % (info['main'] or '?', info['release'] or 'none'))
    if frozen():
        # a packaged build installs nothing from here, whatever the flags: it names the download
        if not info['newer']:
            print('up to date — the latest release is not newer than this copy.')
            return 0
        print('NEWER: %s — a packaged build is replaced, not upgraded in place. Download\n  %s\nand use it in place of this copy '
              '(settings, caches and every review_out folder are kept: they live outside it).'
              % (info['newest'], info.get('bundle') or info.get('release_url') or RELEASES_URL))
        if not info.get('bundle'):
            print('(that release lists no packaged build for this system yet: see its page.)')
        return 1 if a.check else 0
    if co and not a.force:
        # a checkout is updated by git, not pip (pip would replace the live link with a plain copy)
        if a.check:
            print('a git checkout: `pxrd update` pulls it (git pull --ff-only)')
            return 1 if info['newer'] else 0
        print('pulling the checkout (git pull --ff-only) …', flush=True)
        before = head(co)
        try:
            rc = subprocess.call(['git', '-C', co, 'pull', '--ff-only'])
        except OSError as ex:
            print('git is not available (%s); pull the checkout by hand, or --force to pip-install a copy' % ex)
            return 3
        if rc == 0 and before and head(co) == before:
            print('already up to date — nothing changed, nothing to restart.'
                  + (' (main on GitHub is newer, %s: this checkout follows another branch)' % info['newest'] if info['newer'] else ''))
        elif rc == 0:
            print('done — restart the tool to use the pulled code.')
        else:
            print('git pull failed (exit %d): resolve it in the checkout (local changes? not fast-forward?), or --force to pip-install a copy' % rc)
        return rc
    # what this run would install, and whether THAT is newer: `--release` installs the latest release's wheel, which can
    # be behind main (main is bumped before the release is cut) — comparing and reporting the larger of the two announced
    # main's version over a wheel of the version already installed
    use_release = bool(a.release and info.get('wheel') and info.get('release'))
    target, is_newer = info['newest'], info['newer']
    if use_release:
        target = info['release']; is_newer = newer(target, info['installed'])
    if not is_newer:
        if use_release and info['newer']:
            print('the latest release (%s) is not newer than this copy (%s) — nothing to install from it; main is ahead (%s): '
                  '`pxrd update` without --release installs that.' % (target, info['installed'], info['newest']))
        elif not newer(info['installed'], target or '0'):
            print('up to date — nothing to install.')
        else:
            print('this copy (%s) is AHEAD of %s (%s) — nothing to install.'
                  % (info['installed'], 'the latest release' if use_release else 'GitHub', target))
        if not a.force:
            return 0
        print('(--force: installing %s over it)' % (target or 'main'))
    elif a.check:
        rel = info.get('release')
        alt = ''
        if not use_release and rel and info.get('wheel') and newer(rel, info['installed']):
            alt = ' (or --release for the hash-pinned wheel%s)' % ('' if rel == target else ' of %s' % rel)
        print('NEWER: %s — run  pxrd update%s  to install it%s' % (target, ' --release' if use_release else '', alt))
        return 1
    else:
        print('newer: %s — installing' % target)
    if a.release and not info.get('wheel'):
        print('the latest release has no wheel asset; installing from main instead')
    cmd = pip_command('release' if a.release else 'main', info)
    shown = ' '.join(cmd).replace(sys.executable, 'python')
    print('running:  %s' % shown, flush=True)
    if os.name == 'nt' and os.environ.get('PXRD_LAUNCHER') == '1':
        # the running `pxrd` launcher locks Scripts\\pxrd.exe: hand pip to a fresh console that
        # starts after this process has gone
        line = ' '.join('"%s"' % c if ' ' in c else c for c in cmd)
        subprocess.Popen(['cmd', '/c', 'start', '"pxrd update"', 'cmd', '/k',
                          'timeout /t 2 >nul & %s & echo. & echo Done - close this window and start the tool again.' % line])
        print('pip is running in a new window; when it finishes, start the tool again.')
        return 0
    rc = subprocess.call(cmd)
    if rc == 0:
        print('done — restart the tool (close the GUI tab or Ctrl-C it, then run it again) to use %s.' % (target or 'the new version'))
    else:
        print('pip failed (exit %d). Run the line above by hand — on Windows from a fresh Command Prompt.' % rc)
    return rc

if __name__ == '__main__':
    sys.exit(main())
