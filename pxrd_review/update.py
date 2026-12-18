#!/usr/bin/env python3
"""
update — is a newer pxrd-review on GitHub, and install it.

    pxrd update              # install the latest RELEASE's wheel, hash-verified by pip
    pxrd update --check      # only say whether a newer release exists
    pxrd update --main       # the development branch instead: unreleased work, for trying a fix when asked to
    pxrd update --pre        # count release candidates too (PXRD_UPDATE_PRE=1 does the same for the window's chip)

The GUI's version chip (top right) runs check() once per session in a background thread and turns
amber when GitHub has a newer version; its tooltip carries the command above. The check sends
nothing but anonymous GETs (the version file on main, the latest-release record, that release's
checksum file); it gives up after a few seconds when offline, and PXRD_NO_UPDATE_CHECK=1 turns it
off altogether. (PXRD_GITHUB_TOKEN, when set, goes with the release question to api.github.com — for a
machine whose address GitHub has stopped answering anonymously, such as a build machine.)

Releases, not main: an installed copy follows the latest RELEASE — a tagged version whose wheel carries
a published SHA-256 (no hash, no install) and which the release workflow checked before marking it the
latest. main is where the work happens between releases. A git checkout is the exception: it is a
developer's, follows main, and is updated by `git pull`. And so is every copy made BEFORE this rule:
its updater installs main.zip whenever main's version is higher than its own — so main must hold
exactly the release at the moment its version number moves.

A PACKAGED build (the frozen xl-eyes.exe / xl-eyes.app, `paths.frozen()`) has no pip. The same command and
the same button update it all the same (`pxrd_review.selfupdate`): the release's build for this system is
downloaded, checked against its published SHA-256, unpacked beside this copy and asked to test itself; only
then does the new copy take the old one's place, and the tool reopens. There "newest" is the latest RELEASE
alone (main has no build to offer). Where the copy cannot be replaced where it is (opened from the disk
image, a folder this account cannot write), the chip, the panel and `pxrd update` name the download for this
platform (`bundle`) or the release page, as they do when anything in the update fails.
"""
import os, re, sys, json, time, argparse, threading, subprocess, urllib.request

REPO = 'toldxls/xl-eyes'
MAIN_ZIP = 'https://github.com/%s/archive/refs/heads/main.zip' % REPO
MAIN_INIT = 'https://raw.githubusercontent.com/%s/main/pxrd_review/__init__.py' % REPO
RELEASES_URL = 'https://github.com/%s/releases/latest' % REPO
RELEASE_API = 'https://api.github.com/repos/%s/releases/latest' % REPO
RELEASES_API = 'https://api.github.com/repos/%s/releases?per_page=30' % REPO       # pre-releases too: only when asked for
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

API = 'https://api.github.com/'

def _get(url, timeout=TIMEOUT):
    headers = {'User-Agent': 'pxrd-review/%s' % installed(), 'Accept': '*/*'}
    # GitHub rations anonymous questions per network address (60 an hour): a build machine shares its address with many
    # others and is refused. PXRD_GITHUB_TOKEN, when set, is sent with the question — to api.github.com only, never
    # with a download or to any other host.
    token = (os.environ.get('PXRD_GITHUB_TOKEN') or '').strip()
    req = urllib.request.Request(url, headers=headers)
    if token and url.startswith(API):
        req.add_unredirected_header('Authorization', 'Bearer ' + token)   # not carried along, should the API ever redirect elsewhere
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
        return r.read().decode('utf-8', 'replace')

def parse_init(text):
    m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', text or '')
    return m.group(1) if m else None

def pre_releases():
    """PXRD_UPDATE_PRE=1: release candidates count as releases — for trying one before it is the latest."""
    return os.environ.get('PXRD_UPDATE_PRE') == '1'

def _release_record(fetch, pre):
    """The release this copy follows: the one GitHub calls latest — or, asked for pre-releases too, the highest
    version among everything published (a draft is not published)."""
    if not pre:
        return json.loads(fetch(RELEASE_API))
    rels = [r for r in json.loads(fetch(RELEASES_API)) if isinstance(r, dict) and r.get('tag_name') and not r.get('draft')]
    if not rels:
        raise ValueError('no release is published')
    return max(rels, key=lambda r: vkey(r['tag_name']))

def check(fetch=_get, pre=None):
    """What GitHub holds vs what is installed. Never raises: an unreachable network leaves the
    fields None and `error` set."""
    out = {'installed': installed(), 'main': None, 'release': None, 'release_url': RELEASES_URL,
           'wheel': None, 'wheel_name': None, 'sha256': None, 'bundle': None, 'bundle_name': None,
           'update': None, 'update_name': None, 'update_sha256': None, 'update_size': None,
           'newest': None, 'newer': False, 'error': None}
    pre = pre_releases() if pre is None else pre
    errors = []
    try:
        out['main'] = parse_init(fetch(MAIN_INIT))
    except Exception as ex:
        errors.append('main: %s' % ex)
    try:
        j = _release_record(fetch, pre)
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
        texts = {}
        def published(name):
            """The SHA-256 a checksum file of this release gives for `name` (each file read once), or None."""
            for sums in sums_files:
                url = sums['browser_download_url']
                if url not in texts:
                    texts[url] = fetch(url)
                m = re.search(r'(?m)^([0-9a-fA-F]{64})\s+\*?' + re.escape(name) + r'\s*$', texts[url])
                if m:
                    return m.group(1).lower()
            return None
        if whl:
            out['wheel'] = whl.get('browser_download_url'); out['wheel_name'] = whl.get('name')
            out['sha256'] = published(whl['name'])
        if frozen():
            # what a packaged build updates ITSELF from: this release's build for this system, by name, with its hash
            from pxrd_review import selfupdate as S
            suffix = S.asset_suffix()
            up = next((a for a in assets if suffix and str(a.get('name', '')) == 'xl-eyes-%s%s' % (out['release'], suffix)
                       and str(a.get('browser_download_url', '')).startswith(S._download_prefix())), None)
            if up:
                out['update'] = up['browser_download_url']; out['update_name'] = up['name']
                out['update_sha256'] = published(up['name']); out['update_size'] = up.get('size') if isinstance(up.get('size'), int) else None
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
            # the same Update now, done by the build itself (selfupdate) — or, where this copy cannot be replaced
            # where it is, the download (the page links it) and the reason
            from pxrd_review import selfupdate as S
            why = S.why_not()
            return {'status': _state['status'], 'installed': installed(), 'result': _state['result'], 'checkout': None,
                    'frozen': True, 'in_place': not why, 'why_not': why, 'last': S.last_result(),
                    'command': RELEASES_URL, 'pip': RELEASES_URL, 'releases_url': RELEASES_URL}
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
    parent) locks its own exe, so a helper waits for the tool to exit, runs pip, then reopens it.
    A packaged build never pips: it downloads the release's build, checks and tests it, and hands over to it (selfupdate)."""
    with _run_lock:
        if _run['state'] in ('running', 'restarting'):
            return dict(_run)
        _run.update(state='running', log='', rc=None, how='download' if frozen() else None)
    if frozen():
        threading.Thread(target=_frozen_update, args=(list(gui_argv), dict(env_extra)), daemon=True).start()
        return run_status()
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

def _say(msg, replace=False):
    """A line of the update's progress, for the page: `replace` rewrites the last one (the download's count)."""
    with _run_lock:
        lines = _run['log'].split('\n') if _run['log'] else []
        if replace and lines and lines[-1].startswith(msg.split(':')[0] + ':'):
            lines[-1] = msg
        else:
            lines.append(msg)
        _run['log'] = '\n'.join(lines)

def _frozen_update(gui_argv, env_extra):
    """Update now, in a packaged build: stage the newer build (download, SHA-256, its own selftest), then close so the
    new copy can take this one's place and reopen on the same port. Anything wrong, and this copy goes on: the page
    says why and offers the download."""
    from pxrd_review import paths as P, selfupdate as S
    try:
        with _lock:
            info = _state['result']
        if not (info and info.get('update')):
            info = check()
        st = S.stage(info, say=_say)
        relaunch = P.module_argv('pxrd_review.gui.review_gui') + list(gui_argv)
        if '--no-browser' not in relaunch:
            relaunch.append('--no-browser')                   # the open tab reloads; no second tab
        try:
            helper = S.launch_finish(st, relaunch=relaunch, env_extra=env_extra)
            if not S.took_over(helper):
                raise S.UpdateError('the new copy would not take over (it ended with %s) — nothing was changed' % helper.poll())
        except BaseException:
            S.abandon(st)                                     # the stage is nobody's now: the next Update now starts afresh
            raise
    except Exception as ex:
        why = str(ex) if isinstance(ex, S.UpdateError) else 'the update could not be prepared (%s: %s)' % (type(ex).__name__, ex)
        with _run_lock:
            _run.update(state='failed', rc=1, how='download', log=(_run['log'] + '\n' if _run['log'] else '') + why)
        return
    with _run_lock:
        _run.update(state='restarting', rc=0, how='download',
                    log=_run['log'] + '\nclosing — the new copy takes this one\'s place and reopens the tool')
    time.sleep(1.5)                                           # let the page read 'restarting'
    os._exit(0)

def _frozen_main(a, info):
    """`pxrd update` in a packaged build: the same answer as the window's button."""
    from pxrd_review import selfupdate as S
    counting = [False]
    def say(msg, replace=False):                              # the download's count rewrites its own line
        print(('\r' + msg + '   ') if replace else (('\n' if counting[0] else '') + msg), end='' if replace else '\n', flush=True)
        counting[0] = bool(replace)
    download = (info or {}).get('bundle') or (info or {}).get('release_url') or RELEASES_URL
    if a.from_file:
        if not a.sha256:
            print('--from-file needs --sha256 (the SHA-256 the release publishes for that file): nothing is installed without one')
            return 2
    elif not info['newer'] and not a.force:
        print('up to date — the latest release is not newer than this copy.')
        return 0
    elif a.check:
        if info['newer']:
            print('NEWER: %s — run  update  to install it (or: Update now, from the version chip of the window)' % info['newest'])
        return 1 if info['newer'] else 0
    why = S.why_not()
    if why:
        print('this copy cannot be updated where it is: %s.\nThe download: %s' % (why, download))
        return 3
    try:
        st = S.stage(archive=os.path.abspath(a.from_file), sha256=a.sha256, say=say) if a.from_file else S.stage(info, say=say)
        try:
            helper = S.launch_finish(st)
            if not S.took_over(helper):
                raise S.UpdateError('the new copy would not take over (it ended with %s) — nothing was changed' % helper.poll())
        except BaseException:
            S.abandon(st)
            raise
    except Exception as ex:                                   # whatever it was: said in a sentence, with the download, never a traceback
        if not isinstance(ex, S.UpdateError):
            ex = '%s: %s' % (type(ex).__name__, ex)
        print('\nNOT updated: %s\nThe download, to replace this copy by hand: %s' % (ex, download))
        return 3
    print('The new copy (%s) takes this one\'s place as this command ends — a few seconds. Then  update --check  says what is installed.' % st['version'])
    return 0

# ------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(prog='pxrd update', description=__doc__.split('\n\n')[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true', help='only report; install nothing')
    ap.add_argument('--release', action='store_true', help="the latest GitHub release's wheel, hash-verified — the default; kept so older instructions still work")
    ap.add_argument('--main', action='store_true', help='the development branch instead of the latest release: unreleased work, for trying a fix when asked to')
    ap.add_argument('--force', action='store_true', help="install the latest release over this copy even when it is not newer (back from the development branch); on a source checkout, pip-install a copy instead of git pull")
    ap.add_argument('--pre', action='store_true', help='count release candidates (pre-releases) as releases too')
    ap.add_argument('--from-file', metavar='FILE', help='a packaged build only: update from a build already downloaded (with --sha256), not from GitHub')
    ap.add_argument('--sha256', help='the SHA-256 the release publishes for --from-file')
    for hidden in ('--container', '--src', '--pairs', '--exe', '--pid', '--version', '--was', '--relaunch', '--cwd'):
        ap.add_argument(hidden, help=argparse.SUPPRESS)       # the finish step of a packaged build's update (selfupdate)
    ap.add_argument('--finish', action='store_true', help=argparse.SUPPRESS)
    ap.add_argument('--as-app', action='store_true', help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.finish:
        from pxrd_review import selfupdate as S
        return S.finish_main(a)
    if a.from_file:
        if not frozen():
            print('--from-file updates a packaged build (xl-eyes.exe / xl-eyes.app); this install is upgraded with pip:  pxrd update')
            return 2
        return _frozen_main(a, None)
    info = check(pre=True) if a.pre else check()             # without --pre, PXRD_UPDATE_PRE decides
    co = checkout()
    print('installed: pxrd-review %s%s' % (info['installed'], (' (running from the source checkout %s)' % co) if co
                                             else ' (a packaged build)' if frozen() else ''))
    if info['error']:
        print('could not reach GitHub (%s)\ncheck by hand: %s' % (info['error'], RELEASES_URL))
        return 2
    print('on GitHub: main %s, latest release %s' % (info['main'] or '?', info['release'] or 'none'))
    if frozen():
        return _frozen_main(a, info)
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
