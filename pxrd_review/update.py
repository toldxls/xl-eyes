#!/usr/bin/env python3
"""
update — is a newer pxrd-review on GitHub, and install it.

    pxrd update              # install the latest RELEASE's wheel, hash-verified by pip
    pxrd update --check      # only say whether a newer release exists
    pxrd update --main       # the development branch instead: unreleased work, for trying a fix when asked to

The GUI's version chip (top right) runs check() once per session in a background thread and turns
amber when GitHub has a newer version; its tooltip carries the command above. The check sends
nothing but anonymous GETs (the version file on main, the latest-release record, that release's
checksum file); it gives up after a few seconds when offline, and PXRD_NO_UPDATE_CHECK=1 turns it
off altogether.

Releases, not main: an installed copy follows the latest RELEASE — a tagged version whose wheel carries
a published SHA-256 (no hash, no install) and which the release workflow checked before marking it the
latest. main is where the work happens between releases. A git checkout is the exception: it is a
developer's, follows main, and is updated by `git pull`. And so is every copy made BEFORE this rule:
its updater installs main.zip whenever main's version is higher than its own — so main must hold
exactly the release at the moment its version number moves.

A PACKAGED build (the frozen xl-eyes.exe / xl-eyes.app, `paths.frozen()`) has no pip and cannot rewrite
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

def _beside_exe():
    try:
        return os.listdir(os.path.dirname(os.path.abspath(sys.executable)))
    except OSError:
        return []

def bundle_suffixes(platform=None, machine=None):
    """How a release names the packaged build for this machine (packaging/README.md), preferred first."""
    import platform as _pf
    platform = platform or sys.platform
    if platform == 'win32':
        both = ('-windows-x64-setup.exe', '-windows-x64.zip')
        # the installer leaves its uninstaller beside the exe: without one this copy was unzipped, and its next is a zip
        if frozen() and not any(n.lower().startswith('unins') and n.lower().endswith('.exe') for n in _beside_exe()):
            return both[::-1]
        return both
    if platform == 'darwin':
        return ('-macos-%s.dmg' % ('arm64' if (machine or _pf.machine()) == 'arm64' else 'x86_64'),)
    return ()

def vtuple(v):
    """'v0.3.4' -> (0, 3, 4); '0.5.1+dirty' -> (0, 5, 1); '' -> ()"""
    return tuple(int(x) for x in re.findall(r'\d+', (v or '').split('+')[0]))

def vkey(v):
    """What versions are ORDERED by: the release numbers, then the pre-release stage — '0.23.0rc1' comes before
    '0.23.0', which a plain run of its digits (0, 23, 0, 1) put after it: a copy of a release candidate was never
    offered the release."""
    m = re.match(r'[vV]?(\d+(?:\.\d+)*)(?:[-._]?(a|b|rc)(\d*))?', (v or '').split('+')[0].strip())
    if not m:
        return ((), 0, 0)
    return (tuple(int(x) for x in m.group(1).split('.')), {'a': -3, 'b': -2, 'rc': -1}.get(m.group(2), 0), int(m.group(3) or 0))

def newer(a, b):
    """True when version a is newer than version b."""
    return vkey(a) > vkey(b)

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
        # the wheel of THIS release, by name: a stale wheel attached to the wrong release is no upgrade to it
        named = 'pxrd_review-%s-' % (out['release'] or '')
        whl = next((a for a in assets if str(a.get('name', '')).endswith('.whl') and str(a['name']).startswith(named)), None)
        # every checksum file the release carries, the wheel's own first: the packaged builds bring a second one
        # (SHA256SUMS-packaged.txt) that sorts BEFORE SHA256SUMS.txt and does not list the wheel
        sums_files = sorted((a for a in assets if 'sha256' in str(a.get('name', '')).lower() and a.get('browser_download_url')),
                            key=lambda a: (str(a.get('name')) != 'SHA256SUMS.txt', str(a.get('name'))))
        for suffix in bundle_suffixes():
            b = next((a for a in assets if str(a.get('name', '')).endswith(suffix) and a.get('browser_download_url')), None)
            if b:
                out['bundle'] = b['browser_download_url']; out['bundle_name'] = b['name']
                break
        if whl:
            out['wheel'] = whl.get('browser_download_url'); out['wheel_name'] = whl.get('name')
            for sums in sums_files:
                m = re.search(r'(?m)^([0-9a-fA-F]{64})\s+\*?' + re.escape(whl['name']) + r'\s*$', fetch(sums['browser_download_url']))
                if m:
                    out['sha256'] = m.group(1).lower()
                    break
    except Exception as ex:
        errors.append('release: %s' % ex)
    # "newer" is the latest RELEASE for an installed copy and for a packaged build (which is replaced by a release's
    # download); main counts only for a git checkout, which follows it
    cands = [v for v in ((out['main'], out['release']) if (not frozen() and checkout()) else (out['release'],)) if v]
    if cands:
        out['newest'] = max(cands, key=vkey)
        out['newer'] = newer(out['newest'], out['installed'])
    if errors and not cands:
        out['error'] = '; '.join(errors)
    return out

def pip_command(source='release', info=None):
    """The pip command that upgrades: the latest release's wheel with its sha256, so pip verifies the download (the
    default — None when the release names no wheel of its own version, or publishes no SHA-256 for it), or main.zip, the development branch, when asked for by name."""
    if source == 'main':
        url = MAIN_ZIP
    elif info and info.get('wheel') and info.get('sha256'):
        url = info['wheel'] + '#sha256=' + info['sha256']       # never without the hash: an unverified wheel is not what was promised
    else:
        return None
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

def by_hand(co=None, source='release', info=None):
    """The upgrade as one line to paste into a terminal: `git pull` for a checkout, else pip under the name `python`
    (the interpreter's own path means nothing typed elsewhere), the address quoted — a release wheel's carries a '#'.
    Before the release is known (the check has not answered), where the line is to be found."""
    if co:
        return 'git -C "%s" pull --ff-only' % co
    cmd = pip_command(source, info)
    if not cmd:
        return 'the install line at the end of the latest release\'s notes: %s' % RELEASES_URL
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
                'pip': by_hand(co, 'release', _state['result']),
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
    to the latest release's wheel, checked against its SHA-256. POSIX: the server process execs itself afterwards. Windows: the pxrd launcher (our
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
        from pxrd_review import paths as P
        relaunch = P.module_argv('pxrd_review.gui.review_gui') + list(gui_argv)   # never `python -m`: the batch folder is not an import path
        if '--no-browser' not in relaunch:
            relaunch.append('--no-browser')                   # the open tab reloads; no second tab
        if co:
            cmd, how = ['git', '-C', co, 'pull', '--ff-only'], 'git pull'
        else:
            with _lock:
                info = _state['result']
            cmd, how = pip_command('release', info or check()), 'pip'      # the latest release's wheel, hash-verified — never main
            if not cmd:
                with _run_lock:
                    _run.update(state='failed', rc=1, how=how, log='The latest release names no wheel with a published SHA-256 to install. See %s' % RELEASES_URL)
                return
        before = head(co) if co else None
        # every word quoted, and a '%' doubled: a folder or a user name with '&', '^', '(' or '%' in it is one word in a
        # batch file only inside quotes
        q = lambda c: '"%s"' % str(c).replace('%', '%%').replace('"', '""')
        if os.name == 'nt' and not co:
            os.makedirs(P.cache_dir(), exist_ok=True)
            script = os.path.join(P.cache_dir(), 'update_and_restart.cmd')
            pid = os.getpid()
            # chcp 65001: the file is UTF-8, and a user or folder name outside ASCII is read as such
            lines = ['@echo off', 'chcp 65001 >nul', 'title pxrd update', 'echo Waiting for the tool to close ...', 'timeout /t 3 >nul', ':wait',
                     'tasklist /FI "PID eq %d" 2>NUL | find "%d" >NUL && (timeout /t 1 >nul & goto wait)' % (pid, pid),
                     'echo Installing ...', ' '.join(q(c) for c in cmd),
                     'if errorlevel 1 (echo. & echo The update FAILED - close this window and start the tool again. & pause & exit /b 1)']
            lines += ['set "%s=%s"' % (k, str(v).replace('%', '%%')) for k, v in env_extra.items()]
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
    ap.add_argument('--release', action='store_true', help="the latest GitHub release's wheel, hash-verified — the default; kept so older instructions still work")
    ap.add_argument('--main', action='store_true', help='the development branch instead of the latest release: unreleased work, for trying a fix when asked to')
    ap.add_argument('--force', action='store_true', help="install the latest release over this copy even when it is not newer (back from the development branch); on a source checkout, pip-install a copy instead of git pull")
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
    # what this run would install, and whether THAT is newer: the latest release unless the development branch was asked
    # for by name. A release that names no wheel installs nothing — main is never a silent stand-in for it.
    use_main = bool(a.main)
    if not use_main and not (info.get('wheel') and info.get('release') and info.get('sha256')):
        print('the latest release names no wheel with a published SHA-256 — nothing %s.\nThe releases: %s\n'
              '(`pxrd update --main` installs the development branch: unreleased work.)' % ('to install' if a.check else 'was installed', RELEASES_URL))
        return 3
    target = info['main'] if use_main else info['release']
    is_newer = newer(target or '0', info['installed'])
    if use_main:
        # the development branch is asked for by NAME, to try a fix: its number moves only at a release, so "is it newer"
        # says nothing about it — it is installed (pip rebuilds a source archive whatever its version)
        if a.check:
            print('the development branch says %s, this copy %s — `pxrd update --main` installs it whatever the numbers (unreleased work).'
                  % (target or 'a version that could not be read', info['installed']))
            return 1 if is_newer else 0
        print('installing the development branch (%s) — unreleased work; `pxrd update --force` returns to the latest release' % (target or 'version not read'))
    elif not is_newer:
        if info.get('main') and newer(info['main'], info['installed']):
            print('the latest release (%s) is not newer than this copy (%s) — nothing to install. (The development branch is '
                  'ahead, %s: unreleased work — `pxrd update --main` only when asked to try it.)' % (target, info['installed'], info['main']))
        elif not newer(info['installed'], target or '0'):
            print('up to date — nothing to install.')
        else:
            print('this copy (%s) is AHEAD of the latest release (%s) — nothing to install.' % (info['installed'], target))
        if not a.force or a.check:
            return 0
        print('(--force: installing the release %s over it)' % target)
    elif a.check:
        print('NEWER: %s — run  pxrd update  to install it' % target)
        return 1
    else:
        print('newer: %s — installing' % target)
    cmd = pip_command('main' if use_main else 'release', info)
    if a.force and not use_main:
        # pip installs nothing when the wheel's version is the one in place: forced, the tool alone is put back (its
        # libraries were resolved when it was installed)
        cmd = cmd[:-1] + ['--force-reinstall', '--no-deps', cmd[-1]]
    shown = ' '.join(cmd).replace(sys.executable, 'python')
    print('running:  %s' % shown, flush=True)
    if os.name == 'nt' and os.environ.get('PXRD_LAUNCHER') == '1':
        # the running `pxrd` launcher locks Scripts\\pxrd.exe: hand pip to a fresh console that
        # starts after this process has gone
        line = ' '.join('"%s"' % c for c in cmd)
        # '&&' / '||': "Done" is said only when pip succeeded — after a failure (a hash that does not match) it said Done too
        subprocess.Popen(['cmd', '/c', 'start', '"pxrd update"', 'cmd', '/k',
                          'timeout /t 2 >nul & %s && (echo. & echo Done - close this window and start the tool again.) '
                          '|| (echo. & echo The update FAILED - nothing was changed. Close this window.)' % line])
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
