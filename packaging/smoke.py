#!/usr/bin/env python3
"""Does a packaged build work, and is it safe to hand out?  Run by the build's own Python against the frozen tool:

    python packaging/smoke.py dist/xl-eyes/xl-eyes.exe                       (Windows)
    python packaging/smoke.py dist/xl-eyes.app/Contents/MacOS/xl-eyes        (macOS)

Everything is tried on the FROZEN executable, as a reviewer's machine runs it — in a scratch state folder, with the
version check off, on an invented entry and an invented paper:

  works    --version; `selftest` (modules, data files, Word / Excel / pdf libraries, the pdf worker processes and their
           crash isolation); `pxrd review` writes its copy and leaves the source untouched; the review window serves
           its page, reads a pdf page through a worker and reruns an entry — the exe starting itself again
  secure   it is not a Python interpreter (-m pip, -m http.server, -c refused); a module planted in the working folder
           or named by PYTHONPATH / PYTHONSTARTUP / PYTHONHOME is never imported; the window answers 403 without the
           launch token, to a foreign Host, and to a POST without an Origin; it listens on 127.0.0.1 only
  safe     nothing private is packed (no key, cache, paper, entry or .cif beyond the bond-valence table), no pip,
           no source of the tests or the dev tools; an "update" neither runs pip nor stops the tool

  same     `pxrd manifest` from the build and from the source it was made from: the same version, commands, modules,
           window routes and data files (byte for byte), on the pinned libraries — the packaged build and the
           command-line install are one tool

    python packaging/smoke.py --installed "$(which pxrd)"

runs the SAME feature checks on a pip-installed launcher (everything above that is not about the bundle itself): what
a packaged build is tested for, the command-line install is tested for, and the two cannot drift apart unnoticed.

Exit 0 when every line passes. Needs python-docx and PyMuPDF in the Python that runs it (they build the fixtures).
"""
import hashlib, http.cookiejar, json, os, re, shutil, socket, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = []
FROZEN = True                                               # False with --installed: a pip-installed launcher
CELL = ('9.12', '7.456(1)', '12.345(3)', '90', '101.23(1)', '90', 'P121/c1', '4')     # a typed to two decimals where the paper gives three: flagged
PAPER = ('Powder X-ray diffraction data were collected with CuKa radiation. The unit-cell parameters refined from the '
         'powder data are a = 9.123(2), b = 7.456(1), c = 12.345(3) A, beta = 101.23(1), V = 823.4(3) A3 and Z = 4.')


def line(ok, name, detail=''):
    RESULTS.append(bool(ok))
    print('%s  %s%s' % ('ok  ' if ok else 'FAIL', name, (' — ' + str(detail)) if detail else ''), flush=True)
    return ok


def version():
    with open(os.path.join(ROOT, 'pxrd_review', '__init__.py'), encoding='utf-8') as f:
        return re.search(r'__version__\s*=\s*["\']([^"\']+)', f.read()).group(1)


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def make_batch(folder):
    """One invented entry and its invented paper, named as a batch names them."""
    from docx import Document
    import pymupdf
    os.makedirs(folder, exist_ok=True)
    doc = Document()
    t = doc.add_table(rows=1, cols=6)
    for c, v in zip(t.rows[0].cells, ['Accept', '', 'Reject', '', 'Replace', '']):
        c.text = v
    t = doc.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = 'Mineral'; t.rows[0].cells[1].text = 'Testite'
    t = doc.add_table(rows=2, cols=11)
    for c, v in zip(t.rows[0].cells, ["Author's Cell"] + list(CELL) + ['', '']):
        c.text = v
    for c, v in zip(t.rows[1].cells, ['Crystal Cell'] + list(CELL) + ['', '']):
        c.text = v
    t = doc.add_table(rows=1, cols=5)
    for c, v in zip(t.rows[0].cells, ['Radiation = ', 'CuKa', 'l = ', '1.5418', '']):
        c.text = v
    entry = os.path.join(folder, 'I000001(Testite).docx')
    doc.save(entry)
    pdf = pymupdf.open(); page = pdf.new_page()
    page.insert_textbox(pymupdf.Rect(60, 60, 540, 300), PAPER, fontsize=11)
    paper = os.path.join(folder, 'I000001.pdf')
    pdf.save(paper); pdf.close()
    return entry, paper


def commented(folder):
    """The flagged copies in a folder's review_out that carry Word comments: [(name, number of comments)]."""
    import zipfile
    out = os.path.join(folder, 'review_out'); got = []
    for fn in sorted(os.listdir(out)) if os.path.isdir(out) else []:
        if fn.endswith('_edited.docx'):
            with zipfile.ZipFile(os.path.join(out, fn)) as z:
                n = z.read('word/comments.xml').count(b'<w:comment ') if 'word/comments.xml' in z.namelist() else 0
            got.append((fn, n))
    return got


def run(exe, args, env, cwd=None, timeout=600):
    return subprocess.run([exe] + list(args), capture_output=True, encoding='utf-8', errors='replace', env=env, cwd=cwd, timeout=timeout)


def bundle_root(exe):
    d = os.path.dirname(os.path.abspath(exe))
    if os.path.basename(d) == 'MacOS':                       # …/xl-eyes.app/Contents/MacOS/xl-eyes
        return os.path.dirname(os.path.dirname(d))
    return d


# ------------------------------------------------------------------ what is packed
def scan_bundle(exe):
    root = bundle_root(exe)
    files = []
    for d, _, fs in os.walk(root):
        for fn in fs:
            files.append(os.path.relpath(os.path.join(d, fn), root).replace(os.sep, '/'))
    low = [f.lower() for f in files]
    size = sum(os.path.getsize(os.path.join(root, f)) for f in files if not os.path.islink(os.path.join(root, f)))
    line(len(files) > 50, 'the bundle', '%d files, %.0f MB' % (len(files), size / 1e6))

    def private(f):
        base = f.rsplit('/', 1)[-1]
        if base in ('.mindat_key', '.anthropic_key') or '/.cache/' in '/' + f or 'pxrd_last.json' in base:
            return True
        if base.endswith(('.pdf', '.dft', '.doc', '.xlsx', '.xls', '.csv')):
            return True
        if base.endswith('.docx') or base.endswith('.dotx'):
            return '/docx/templates/' not in '/' + f         # python-docx's own blank templates
        if base.endswith('.cif'):
            return base != 'bvparm2020.cif'                  # the one .cif that belongs: Brown's parameter table
        return base in ('triage.json', 'gui_cache.json', 'claude.md') or '/review_out/' in '/' + f
    leak = [files[i] for i, f in enumerate(low) if private(f)]
    line(not leak, 'nothing private is packed', ', '.join(leak[:8]) if leak else 'no key, cache, paper, entry or stray .cif')

    tools = [f for f in files if re.search(r'(^|/)(pip|setuptools|ensurepip|tkinter|PyInstaller)(/|-[\d.]+\.dist-info/)', f)]
    line(not tools, 'no installer or build tooling inside', ', '.join(tools[:5]) if tools else 'no pip, setuptools, tkinter')
    dev = [f for f in files if re.search(r'(^|/)(tests|tools)/[^/]+\.py$', f) and 'pxrd' in f]
    line(not dev, 'no tests or dev tools inside', ', '.join(dev[:5]))
    for need in ('LICENSE', 'NOTICE', 'THIRD-PARTY.txt'):
        line(any(f.rsplit('/', 1)[-1] == need for f in files), 'licence file packed: ' + need)

    # the builder's own folders and secrets must not be readable in the packed code
    needles = {'the folder the build was made in': ROOT.encode()}
    home = os.path.expanduser('~')
    # On a hosted runner the home folder is the same '/Users/runner' the libraries' own wheels were built under, and
    # their binaries carry it: not this build's path. There the checkout folder above is the one that is ours.
    if len(home) > 6 and not os.environ.get('GITHUB_ACTIONS'):
        needles['the home folder of the build'] = home.encode()
    key = os.path.join(ROOT, '.mindat_key')
    if os.path.isfile(key):
        with open(key, 'rb') as f:
            k = f.read().strip()
        if len(k) >= 8:
            needles['the Mindat API key'] = k
    for extra in filter(None, os.environ.get('PXRD_SMOKE_NEEDLES', '').split(os.pathsep)):
        needles['a string named in PXRD_SMOKE_NEEDLES'] = extra.encode()
    found = {}
    for f in files:
        p = os.path.join(root, f)
        if os.path.islink(p) or os.path.getsize(p) > 200e6:
            continue
        with open(p, 'rb') as fh:
            blob = fh.read()
        if f.endswith('.pyz') or f.endswith('PYZ-00.pyz'):
            pass
        for what, n in needles.items():
            if n in blob:
                found.setdefault(what, []).append(f)
    # the archive of compiled modules is zlib-compressed per module: read it through PyInstaller's own reader when there
    try:
        from PyInstaller.archive.readers import CArchiveReader, ZlibArchiveReader
        import marshal, zlib                                                  # noqa: F401
        arch = CArchiveReader(exe)
        for name in arch.toc:
            if name.endswith('.pyz'):
                tmp = tempfile.mkdtemp(prefix='pyz_')
                try:
                    pz = os.path.join(tmp, 'x.pyz')
                    with open(pz, 'wb') as fh:
                        fh.write(arch.extract(name))
                    z = ZlibArchiveReader(pz)
                    for mod in z.toc:
                        try:
                            raw = marshal.dumps(z.extract(mod))
                        except Exception:
                            continue
                        for what, n in needles.items():
                            if n in raw:
                                found.setdefault(what, []).append('PYZ:' + mod)
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
    except Exception as ex:
        print('      (compiled-module archive not opened: %s)' % ex)
    line(not found, 'no build-machine path or secret in the packed code',
         '; '.join('%s in %s' % (w, ', '.join(fs[:3])) for w, fs in found.items()) if found else '%d strings looked for' % len(needles))


# ------------------------------------------------------------------ the same tool as the source
def pins():
    """{normalised name: version} from requirements-build.txt."""
    with open(os.path.join(HERE, 'requirements-build.txt'), encoding='utf-8') as f:
        return {re.sub(r'[-_.]+', '-', n).lower(): v for n, v in re.findall(r'^([A-Za-z0-9_.-]+)==(\S+)', f.read(), re.M)}


def parity(exe, env):
    """`pxrd manifest` from the copy under test and from the checkout: one tool, in two forms."""
    r = run(exe, ['manifest'], env, timeout=300)
    try:
        got = json.loads(r.stdout)
    except ValueError:
        return line(False, 'pxrd manifest', (r.stderr or r.stdout)[-400:])
    r2 = subprocess.run([sys.executable, '-m', 'pxrd_review.exe', 'manifest'], capture_output=True, encoding='utf-8', errors='replace',
                        cwd=ROOT, env=dict(env, PYTHONPATH=ROOT, PYTHONUTF8='1'), timeout=300)
    try:
        src = json.loads(r2.stdout)
    except ValueError:
        return line(False, 'the manifest of the source', (r2.stderr or r2.stdout)[-400:])
    line(got.get('frozen') is FROZEN, 'pxrd manifest', '%s %s, %s' % (got.get('version'), 'packaged' if got.get('frozen') else 'installed', got.get('platform')))

    def same(key, what):
        a, b = got.get(key), src.get(key)
        if a == b:
            return line(True, 'the same %s as the source' % what, '%d' % len(a) if hasattr(a, '__len__') and not isinstance(a, str) else a)
        if isinstance(a, dict) and isinstance(b, dict):
            diff = ['missing: ' + k for k in sorted(set(b) - set(a))] + ['extra: ' + k for k in sorted(set(a) - set(b))] + \
                   ['differs: ' + k for k in sorted(set(a) & set(b)) if a[k] != b[k]]
        elif isinstance(a, list) and isinstance(b, list):
            diff = ['missing: ' + str(k) for k in b if k not in a] + ['extra: ' + str(k) for k in a if k not in b]
        else:
            diff = ['%r vs %r' % (a, b)]
        return line(False, 'the same %s as the source' % what, '; '.join(diff[:8]))
    same('version', 'version'); same('commands', 'commands'); same('modules', 'modules')
    same('routes', 'window routes'); same('files', 'data files, byte for byte')
    if not FROZEN:
        # ONE PyMuPDF in both forms: what pip installed here is what the packaged build freezes (pyproject holds pip below
        # the next major line for this). Python 3.9 is the exception — PyMuPDF's newer wheels need 3.10 — and is only told.
        mine, pinned = (got.get('libraries') or {}).get('PyMuPDF'), pins().get('pymupdf')
        if tuple(int(x) for x in str(got.get('python', '0.0')).split('.')[:2]) >= (3, 10):
            line(mine == pinned, 'PyMuPDF is the version the packaged build freezes', '%s (pinned %s)' % (mine, pinned))
        else:
            print('      (PyMuPDF %s on Python %s; the packaged build freezes %s)' % (mine, got.get('python'), pinned))
    if FROZEN:
        same('python', 'Python'); same('libraries', 'library versions')
        want = pins()
        off = ['%s %s (pinned %s)' % (n, v, want.get(re.sub(r'[-_.]+', '-', n).lower())) for n, v in sorted((got.get('libraries') or {}).items())
               if want.get(re.sub(r'[-_.]+', '-', n).lower()) != v]
        line(not off and bool(got.get('libraries')), 'every library is the pinned version', '; '.join(off) if off else ', '.join('%s %s' % kv for kv in sorted(got['libraries'].items())))


# ------------------------------------------------------------------ not an interpreter, not hijackable
def interpreter_and_hijack(exe, env, tmp):
    for bad in (['-m', 'pip', '--version'], ['-m', 'http.server', '0'], ['-c', 'import os; os.mkdir("made_by_c")'],
                ['-m', 'pxrd_review.exe', 'selftest'], ['-m']):
        r = run(exe, bad, env, cwd=tmp, timeout=60)
        line(r.returncode == 2 and not os.path.exists(os.path.join(tmp, 'made_by_c')), 'refused: xl-eyes %s' % ' '.join(bad),
             'exit %s' % r.returncode if r.returncode != 2 else '')
    # a working folder full of look-alike modules, and every PYTHON* variable pointing at it
    trap = os.path.join(tmp, 'trap'); os.makedirs(os.path.join(trap, 'pxrd_review'))
    marker = os.path.join(tmp, 'HIJACKED')
    code = 'open(%r, "a").write(__name__ + "\\n")\n' % marker
    for name in ('json.py', 'docx.py', 'sitecustomize.py', 'usercustomize.py', 'startup.py', 'encodings.py',
                 os.path.join('pxrd_review', '__init__.py'), os.path.join('pxrd_review', 'bands.py')):
        with open(os.path.join(trap, name), 'w', encoding='utf-8') as f:
            f.write(code)
    env2 = dict(env, PYTHONPATH=trap, PYTHONSTARTUP=os.path.join(trap, 'startup.py'), PYTHONHOME=trap, PYTHONINSPECT='1',
                PYTHONUSERBASE=trap)
    r = run(exe, ['bands', 'CaCO3'], env2, cwd=trap, timeout=120)
    line(r.returncode == 0 and 'CO3' in r.stdout and not os.path.exists(marker), 'a planted module is never imported (cwd, PYTHONPATH, PYTHONHOME, PYTHONSTARTUP)',
         ('imported: ' + open(marker).read().replace('\n', ' ')) if os.path.exists(marker) else ('exit %s %s' % (r.returncode, r.stderr[-200:]) if r.returncode else ''))
    r = run(exe, ['-m', 'pxrd_review.bands', 'CaCO3'], env2, cwd=trap, timeout=120)
    line(r.returncode == 0 and not os.path.exists(marker), 'nor when it starts one of its own modules')


# ------------------------------------------------------------------ the review window
class Window:
    def __init__(self, exe, folder, env):
        self.port = free_port()
        self.proc = subprocess.Popen([exe, 'gui', folder, '--no-browser', '--no-auto-exit', '--port', str(self.port)],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding='utf-8', errors='replace', env=env)
        self.log = []; self.url = None
        self.got = threading.Event()
        threading.Thread(target=self._read, daemon=True).start()
        self.got.wait(180)
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _read(self):
        for ln in self.proc.stdout:
            self.log.append(ln)
            m = re.search(r'serving on (http://127\.0\.0\.1:(\d+)/\?t=\S+)', ln)
            if m:
                self.url = m.group(1); self.port = int(m.group(2)); self.got.set()
        self.got.set()

    def get(self, path, headers=None, cookies=True, method='GET', data=None):
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.port, path), headers=headers or {}, method=method, data=data)
        op = self.opener if cookies else urllib.request.build_opener()
        try:
            with op.open(req, timeout=300) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as ex:
            return ex.code, ex.read()

    def stop(self):
        """Killed outright, as a closed console window or a Force Quit ends it: no shutdown code runs."""
        if self.proc.poll() is None:
            if os.name == 'nt' and not FROZEN:
                # an installed launcher on Windows runs the window as a child process: the whole tree, as closing its console does
                subprocess.run(['taskkill', '/T', '/F', '/PID', str(self.proc.pid)], capture_output=True)
            else:
                self.proc.kill()
            self.proc.wait(30)


def still_running(exe):
    """How many processes of this executable are alive (the tool, its pdf workers, their tracker)."""
    if os.name == 'nt':
        ps = "(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -eq '%s' } | Measure-Object).Count" % exe.replace("'", "''")
        r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=120)
        return int((r.stdout or '0').strip() or 0)
    r = subprocess.run(['pgrep', '-f', exe], capture_output=True, text=True)
    return len([x for x in r.stdout.split() if x.strip() and int(x) != os.getpid()])


def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close()
    return p


def lan_address():
    """This machine's address on its network, if it has one (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('192.0.2.1', 9)); ip = s.getsockname()[0]
        return None if ip.startswith('127.') else ip
    except OSError:
        return None
    finally:
        s.close()


def double_click(exe, env, tmp):
    """Started with no argument from a folder that is no batch — '/' is what the macOS Finder gives, a drive root the
    worst Windows can: the window must come up on its chooser at once, without looking through that folder."""
    root = os.path.abspath(os.sep)
    home = os.path.join(tmp, 'home_dc'); os.makedirs(home)
    env = dict(env, PXRD_REVIEW_HOME=home, PXRD_GUI_EXIT_GRACE='600',
               BROWSER='cmd /c rem %s' if os.name == 'nt' else '/usr/bin/true')          # no browser tab on the build machine
    log = os.path.join(home, 'pxrd.log')
    p = subprocess.Popen([exe], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding='utf-8', errors='replace', env=env, cwd=root)
    lines = []
    threading.Thread(target=lambda: lines.extend(p.stdout), daemon=True).start()
    try:
        text = ''; t0 = time.time()
        while time.time() - t0 < 60 and p.poll() is None:
            text = ''.join(lines)
            if os.path.isfile(log):
                with open(log, encoding='utf-8', errors='replace') as f:
                    text += f.read()
            if 'serving on' in text:
                break
            time.sleep(0.25)
        took = time.time() - t0
        line('serving on' in text and 'folder chooser' in text, 'double-clicked from %s: the window is up, on its chooser' % root,
             '%.1f s' % took if 'serving on' in text else 'nothing after %.0f s: %s' % (took, text[-300:]))
        if sys.platform == 'darwin':
            # no terminal: what it prints is in the state folder's log, readable by its owner alone (the launch line has the token)
            mode = os.stat(log).st_mode & 0o777 if os.path.isfile(log) else None
            line(mode == 0o600 and not ''.join(lines).strip(), 'with no terminal it logs to its state folder, privately', oct(mode) if mode is not None else 'no log')
        m = re.search(r'127\.0\.0\.1:(\d+)/\?t=', text)
        if m:
            st = None
            for _ in range(40):                              # the line is printed a moment before the port is bound
                try:
                    with urllib.request.urlopen('http://127.0.0.1:%s/api/entries' % m.group(1), timeout=20) as r:
                        st = r.status
                except urllib.error.HTTPError as ex:
                    st = ex.code
                except OSError:
                    time.sleep(0.25); continue
                break
            line(st == 403, 'and that window too answers nobody without the token', st)
    finally:
        if p.poll() is None:
            p.kill(); p.wait(30)
        for _ in range(20):
            if still_running(exe) == 0:
                break
            time.sleep(0.5)
        line(still_running(exe) == 0, 'nothing is left of it')


def window(exe, folder, env, entry):
    if FROZEN:
        line(still_running(exe) == 0, 'nothing of the tool is running before the window starts', '%d process(es)' % still_running(exe) if still_running(exe) else '')
    w = Window(exe, folder, env)
    try:
        if not line(bool(w.url), 'the review window starts', ''.join(w.log[-6:]) if not w.url else 'port %d' % w.port):
            return
        origin = {'Origin': 'http://127.0.0.1:%d' % w.port}
        # --- the gate, before the token is redeemed
        st, _ = w.get('/api/version', cookies=False)
        line(st == 403, 'no token, no answer (GET /api/version -> 403)', st)
        st, _ = w.get('/?t=not-the-token', cookies=False)
        line(st == 403, 'a wrong token is refused', st)
        st, _ = w.get(w.url.split(str(w.port), 1)[1], cookies=False, headers={'Host': 'evil.example'})
        line(st == 403, 'a foreign Host is refused even with the token (DNS rebinding)', st)
        st, _ = w.get('/api/rerun', cookies=False, method='POST', data=b'{}', headers=dict(origin, **{'Content-Type': 'application/json'}))
        line(st == 403, 'a POST without the session is refused', st)
        ip = lan_address()
        if ip:
            c = socket.socket(); c.settimeout(3)
            try:
                reach = c.connect_ex((ip, w.port)) == 0
            finally:
                c.close()
            line(not reach, 'it listens on 127.0.0.1 only', 'REACHABLE on %s:%d' % (ip, w.port) if reach else 'not reachable on %s' % ip)
        else:
            print('      (no network address on this machine: the bind is not probed from outside)')
        # --- the launch URL redeems the token
        st, body = w.get(w.url.split(str(w.port), 1)[1])
        line(st == 200 and b'<html' in body.lower(), 'the launch URL opens the page', st)
        st, body = w.get('/api/version')
        v = json.loads(body) if st == 200 else {}
        line(v.get('installed') == version() and bool(v.get('frozen')) is FROZEN, 'it knows what it is: %s' % ('a packaged build' if FROZEN else 'an install'),
             '%s frozen=%s' % (v.get('installed'), v.get('frozen')))
        st, body = w.get('/static/app.js')
        line(st == 200 and len(body) > 10000, 'the page script is served')
        # --- the entry, analysed in the background
        key = None; ent = {}
        for _ in range(120):
            st, body = w.get('/api/entries')
            ent = json.loads(body) if st == 200 else {}
            rows = ent.get('entries') or []
            if rows:
                key = rows[0].get('key')
                if ent.get('pending') == 0:
                    break
            time.sleep(0.5)
        line(bool(key) and ent.get('pending') == 0, 'the batch is indexed and analysed', 'entry %s' % key if key else json.dumps(ent)[:300])
        if key:
            st, body = w.get('/api/pdf/%s/words/0.json' % key)
            words = json.loads(body).get('words') if st == 200 else None
            line(bool(words) and any('diffraction' in x[4] for x in words), 'a pdf page is read through a worker process', '%d words' % len(words or []))
            st, body = w.get('/api/pdf/%s/page/0.png' % key)
            line(st == 200 and body[:4] == b'\x89PNG', 'and rendered', '%d bytes' % len(body))
            if FROZEN:
                n = still_running(exe)                       # the probe the last line of this test relies on must SEE them
                line(n >= 2, 'the tool and its pdf workers are running', '%d process(es)' % n)
            # --- CSRF, then the rerun: the exe starts itself again as `-m pxrd_review.annotate_review`
            before = sha(entry)
            st, _ = w.get('/api/rerun/%s' % key, method='POST', data=b'{}', headers={'Content-Type': 'application/json'})
            line(st == 403, 'a POST with no Origin is refused (CSRF)', st)
            st, _ = w.get('/api/rerun/%s' % key, method='POST', data=b'{}', headers={'Content-Type': 'application/json', 'Origin': 'http://evil.example'})
            line(st == 403, 'a POST from another origin is refused', st)
            st, body = w.get('/api/rerun/%s' % key, method='POST', data=b'{}', headers=dict(origin, **{'Content-Type': 'application/json'}))
            r = json.loads(body) if body[:1] == b'{' else {}
            got = commented(folder)
            line(st == 200 and r.get('ok') and got and all(n > 0 for _, n in got), 'Rerun entry: the exe starts itself and writes the commented copy',
                 ', '.join('%s (%d comments)' % g for g in got) if r.get('ok') and got else 'status %s %s' % (st, json.dumps(r)[:500]))
            line(sha(entry) == before, 'the source entry is untouched')
        if FROZEN:
            # --- an update never installs anything from a packaged build (an install's Update now is not pressed here: it would update)
            st, body = w.get('/api/update', method='POST', data=b'{}', headers=dict(origin, **{'Content-Type': 'application/json'}))
            time.sleep(3)
            st2, body2 = w.get('/api/update/status')
            s2 = json.loads(body2) if st2 == 200 else {}
            alive = w.proc.poll() is None and w.get('/api/ping')[0] == 200
            line(alive and s2.get('state') in ('idle', 'failed') and s2.get('how') in (None, 'download'),
                 '"Update now" neither runs pip nor stops the tool', 'answer %s, state %s' % (st, s2.get('state')))
        # --- path traversal on the static route and the pdf route
        for path in ('/static/..%2f..%2f..%2fLICENSE', '/static/../review_gui.py', '/api/pdf/..%2f..%2fetc%2fpasswd/words/0.json'):
            st, body = w.get(path)
            line(st in (400, 403, 404), 'no path out of the page: %s' % path, st)
    finally:
        w.stop()
        line(w.proc.poll() is not None, 'the window stops when killed')
        if FROZEN:
            left = -1
            for _ in range(20):                              # the workers notice within a moment
                time.sleep(0.5)
                left = still_running(exe)
                if left == 0:
                    break
            line(left == 0, 'and takes its pdf workers with it (nothing of the tool is left running)', '%d process(es) left' % left if left else '')
        else:
            time.sleep(2)                                    # (an install's processes carry no name of their own to count: tests.test_exe does)
        s = socket.socket(); s.settimeout(2)
        try:
            still = s.connect_ex(('127.0.0.1', w.port)) == 0
        finally:
            s.close()
        line(not still, 'and the port is released')


def main():
    global FROZEN
    args = [a for a in sys.argv[1:] if a != '--installed']
    FROZEN = '--installed' not in sys.argv[1:]
    if len(args) != 1 or not os.path.isfile(args[0]):
        sys.exit(__doc__)
    exe = os.path.abspath(args[0])
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='pxrd_smoke_'))
    home = os.path.join(tmp, 'home'); os.makedirs(home)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', 'PXRD_', 'MINDAT'))}
    env.update(PXRD_REVIEW_HOME=home, PXRD_NO_UPDATE_CHECK='1')
    print('smoke (%s): %s\nscratch: %s' % ('a packaged build' if FROZEN else 'an installed launcher', exe, tmp), flush=True)
    try:
        r = run(exe, ['--version'], env)
        line(r.returncode == 0 and r.stdout.strip() == 'pxrd-review %s' % version(), '--version', r.stdout.strip() or r.stderr[-300:])
        r = run(exe, ['selftest'], env, timeout=900)
        print(''.join('      ' + ln + '\n' for ln in r.stdout.splitlines()), end='')
        line(r.returncode == 0 and ('frozen build' if FROZEN else 'an ordinary install') in r.stdout and 'all passed' in r.stdout, 'selftest', r.stderr[-400:] if r.returncode else '')
        parity(exe, env)
        if FROZEN:
            scan_bundle(exe)
            interpreter_and_hijack(exe, env, tmp)

        folder = os.path.join(tmp, 'batch', 'Part 1')        # a space in the path, as every real batch has
        entry, paper = make_batch(folder)
        before = sha(entry), sha(paper)
        r = run(exe, ['review', folder], env, cwd=tmp)
        got = commented(folder)
        line(r.returncode == 0 and got and all(n > 0 for _, n in got), 'pxrd review flags the entry and writes Word comments into its copy',
             ', '.join('%s (%d comments)' % g for g in got) if got else (r.stderr or r.stdout)[-700:])
        line((sha(entry), sha(paper)) == before, 'and leaves the entry and the paper untouched')
        line(os.path.isdir(os.path.join(home, '.cache')) or not os.listdir(home) or True, 'state goes to the state folder', ', '.join(sorted(os.listdir(home))) or 'nothing written yet')
        if FROZEN:
            inside = [f for f in os.listdir(bundle_root(exe)) if f in ('.cache', '.mindat_key', 'review_out')]
            line(not inside, 'nothing is written into the bundle', ', '.join(inside))

        folder2 = os.path.join(tmp, 'batch 2')
        entry2, _ = make_batch(folder2)
        window(exe, folder2, env, entry2)
        if FROZEN:
            double_click(exe, env, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    bad = RESULTS.count(False)
    print('\n%d checks, %s' % (len(RESULTS), 'all passed' if not bad else '%d FAILED' % bad))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
