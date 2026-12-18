"""The front door of the frozen build — the zipped folder holding `xl-eyes.exe` (packaging/pxrd.spec).

    xl-eyes.exe                         double-clicked: the review window (`pxrd gui`), on its folder chooser
    xl-eyes.exe "C:\\…\\Part 1"           a folder dragged onto it: the review window on that folder
    xl-eyes.exe review "C:\\…\\Part 1"    every `pxrd` sub-command, as the installed launcher takes it

`pxrd selftest` (is this copy whole?) and `pxrd manifest` (what is in it) live here too, and the installed launcher
answers them the same way: the packaged build and a pip install are ONE tool, and `manifest` is how a build proves it —
the same commands, modules, window routes and data files, byte for byte (packaging/smoke.py compares the two).

A frozen build has no Python beside it: `sys.executable` IS the tool. The code that starts one of its own modules in a
fresh process — the GUI's Rerun (`annotate_review`), the relaunch after an update — asks `paths.module_argv`, which for
a packaged build is `<exe> -m <module>`; the exe answers that one form itself (`run_module`), and ONLY for the modules
the launcher can start. `xl-eyes.exe -m pip`, `-m http.server` or `-c "…"` are refused (here, and for the forms
multiprocessing reserves, in packaging/pxrd_entry.py before anything runs). That is tidiness, not a wall: whoever can
start the exe can start anything else too.

Nothing here but `selftest` and `manifest` runs in an ordinary install.
"""
import os, sys

USAGE_M = 'pxrd: only the tool\'s own modules can be started this way (-m pxrd_review.…), not %r'


def modules():
    """The modules `-m` may start: exactly what the launcher's sub-commands map to."""
    from pxrd_review import cli
    return set(cli.MODULE.values())


def run_module(mod, args):
    """`python -m mod args…`, in this process. The module runs as __main__, so its own exit code and its own
    `if __name__ == '__main__'` path are the ones an installed copy takes."""
    if mod not in modules():
        print(USAGE_M % mod, file=sys.stderr)
        return 2
    import runpy
    sys.argv = [mod] + list(args)
    runpy.run_module(mod, run_name='__main__', alter_sys=True)
    return 0


def _own_console():
    """True when the console window belongs to this process alone (Windows, double-clicked or a folder dropped on the
    exe): it closes the moment the process ends, taking any message with it. Asked ONCE, at the start — later the pdf
    workers share the console and the count says nothing — and only of a window someone can see and type into: a
    hidden console (a scheduled task) would wait for a key for ever."""
    if os.name != 'nt':
        return False
    try:
        import ctypes
        k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
        buf = (ctypes.c_uint * 4)()
        if k32.GetConsoleProcessList(buf, 4) > 1:
            return False
        win = k32.GetConsoleWindow()
        return bool(win) and bool(u32.IsWindowVisible(win)) and sys.stdin is not None and sys.stdin.isatty()
    except Exception:
        return False


def _hold(code, log=None, own=False):
    """A failure is never silent: in a console window of its own (`own`, found at the start) it is kept on screen until
    a key is pressed; from the macOS app, which has no window at all, an alert names the log."""
    if code in (0, None):
        return
    if own:
        try:
            input('\nThe tool stopped (see above). Press Enter to close this window. ')
        except Exception:
            pass
    elif log:
        try:
            import subprocess
            subprocess.run(['osascript', '-e', 'on run argv', '-e',
                            'display alert "xl-eyes stopped" message ("What went wrong is written in " & item 1 of argv) as critical',
                            '-e', 'end run', log], capture_output=True, timeout=120)
        except Exception:
            pass


def _windowless_log(argv):
    """The macOS app opened from the Finder has no terminal: what the tool prints goes to a log in its state folder
    (pxrd.log, this launch only). "From the Finder" is told by the parent process being launchd — a run in a terminal
    whose output is piped or redirected keeps its output. The file is the owner's alone (the launch line carries the
    session token), is never written THROUGH a link, and takes the process's own stdout and stderr too, so that what
    the pdf workers and MuPDF print lands in it as well."""
    from pxrd_review import paths as P
    # (a tool reopened after an update comes with arguments — its folder, its port — and is the Finder's all the same;
    #  the finish step of an update is not: its own output is the update's log)
    if not (P.frozen() and sys.platform == 'darwin') or (argv[:1] == ['update'] and '--finish' in argv):
        return None
    try:
        if os.getppid() != 1 or (sys.stdout is not None and sys.stdout.isatty()):
            return None
        os.makedirs(P.data_home(), exist_ok=True)
        path = os.path.join(P.data_home(), 'pxrd.log')
        if os.path.islink(path):
            os.unlink(path)                                  # the link goes, not what it points at
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_APPEND | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        os.fchmod(fd, 0o600)                                 # an older log may have been left readable
        for std in (1, 2):
            try:
                os.dup2(fd, std)
            except OSError:
                pass
        f = os.fdopen(fd, 'w', buffering=1, encoding='utf-8', errors='replace')
        sys.stdout = sys.stderr = f
        return path
    except Exception:
        return None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    code = 0
    own = _own_console()                                     # before anything is started in this console
    log = _windowless_log(argv)
    argv = [x for x in argv if not x.startswith('-psn')]     # an old Finder's process serial number
    try:
        if argv and argv[0] == '-m':
            if len(argv) < 2:
                print(USAGE_M % '', file=sys.stderr); code = 2
            else:
                code = run_module(argv[1], argv[2:])
        elif argv and argv[0] in ('-c', '-I', '-E', '-s', '-S', '-B', '-u', '-X', '-W'):
            # an interpreter flag: something took the exe for a Python. (multiprocessing's own children never get here —
            # freeze_support() in the entry script answers them first.)
            print('pxrd: this is the review tool, not a Python interpreter (%s is not a command)' % argv[0], file=sys.stderr); code = 2
        elif argv and argv[0] == 'selftest':
            code = selftest()
        elif argv and argv[0] == 'manifest':
            code = print_manifest()
        else:
            from pxrd_review import cli
            if not argv:
                argv = ['gui']                               # double-clicked: nothing was typed in any folder
                cli.USE_CWD = False
            elif len(argv) == 1 and os.path.isabs(argv[0]) and os.path.isdir(argv[0]) and argv[0] not in cli.MODULE:
                # a folder dropped on the exe arrives as a full path. A bare word is a command even when the folder it
                # is typed in holds one of that name ('review' beside a Review/ — the window opened on the subfolder)
                argv = ['gui', argv[0]]
            sys.argv = [sys.argv[0]] + argv
            cli.main()
    except SystemExit as ex:
        code = ex.code
        if isinstance(code, str):                            # sys.exit('message'): the message is the error
            print(code, file=sys.stderr); code = 1
    except KeyboardInterrupt:
        code = 130
    except BaseException:
        import traceback
        traceback.print_exc(); code = 1
    _hold(code, log, own)
    return code or 0


# ------------------------------------------------------------------ manifest
LIBRARIES = ('PyMuPDF', 'python-docx', 'lxml', 'openpyxl', 'et_xmlfile', 'typing_extensions', 'Flask', 'Werkzeug', 'Jinja2',
             'MarkupSafe', 'itsdangerous', 'click', 'blinker', 'certifi')
SOURCES_DIGEST = 'pxrd-sources.sha256'                       # written into a packaged build by packaging/pxrd.spec


def source_digest(pkg):
    """One SHA-256 over every .py of the package (path and bytes, in order): what the CODE is. A packaged build keeps
    its modules compiled in an archive, so the build recipe writes this number beside them at the moment it packs the
    sources — two copies with the same modules, routes and data files but different code no longer look the same."""
    import hashlib
    h = hashlib.sha256()
    for d, dirs, names in os.walk(pkg):
        dirs[:] = sorted(x for x in dirs if x != '__pycache__' and not x.startswith('.'))
        for fn in sorted(names):
            if fn.endswith('.py'):
                path = os.path.join(d, fn)
                with open(path, 'rb') as f:
                    h.update(('%s\0' % os.path.relpath(path, pkg).replace(os.sep, '/')).encode()); h.update(f.read()); h.update(b'\0')
    return h.hexdigest()


def manifest():
    """What this copy of the tool IS, in a form two copies can be compared by: its version, the launcher's commands,
    every module, one digest of the modules' source, every route of the window, every data file with its SHA-256, the
    libraries it runs on, and the folder it runs from. A packaged
    build and the source it was made from must give the same answer (the libraries apart, for an unpinned install)."""
    import hashlib, importlib.metadata, pkgutil, platform
    import pxrd_review
    from pxrd_review import cli, paths as P
    from pxrd_review.gui import review_gui as G
    pkg = os.path.dirname(os.path.abspath(pxrd_review.__file__))
    files = {}
    for d, dirs, names in os.walk(pkg):
        dirs[:] = sorted(x for x in dirs if x != '__pycache__' and not x.startswith('.'))
        for fn in sorted(names):
            if fn.startswith('.') or fn.endswith(('.py', '.pyc', '.pyo')):
                continue
            path = os.path.join(d, fn)
            with open(path, 'rb') as f:
                files[os.path.relpath(path, pkg).replace(os.sep, '/')] = hashlib.sha256(f.read()).hexdigest()
    if P.frozen():
        try:
            with open(os.path.join(getattr(sys, '_MEIPASS', ''), SOURCES_DIGEST), encoding='utf-8') as f:
                code = f.read().strip()
        except OSError:
            code = None
    else:
        code = source_digest(pkg)
    libs = {}
    for name in LIBRARIES:
        try:
            libs[name] = importlib.metadata.version(name)
        except Exception:
            libs[name] = None
    routes = sorted('%s %s' % (','.join(sorted(r.methods - {'HEAD', 'OPTIONS'})), r.rule) for r in G.app.url_map.iter_rules())
    return {'version': pxrd_review.__version__, 'frozen': P.frozen(), 'platform': sys.platform, 'machine': platform.machine(),
            'python': platform.python_version(), 'package': pkg, 'code': code,
            'commands': sorted(cli.MODULE) + ['manifest', 'selftest'],
            'modules': ['pxrd_review'] + sorted(m.name for m in pkgutil.walk_packages(pxrd_review.__path__, prefix='pxrd_review.')),
            'routes': routes, 'files': files, 'libraries': libs}


def print_manifest(out=None):
    import json
    print(json.dumps(manifest(), indent=1, sort_keys=True), file=out or sys.stdout)
    return 0


# ------------------------------------------------------------------ selftest
def _end_worker(*_):
    """Runs IN a pdf worker: the process stops dead, mid-call, as it does when MuPDF faults on a malformed page."""
    os._exit(70)


def selftest(out=None):
    """Every part a frozen copy can lose in the packing, tried once: each module imports, each data file loads, the
    document libraries find their own templates, a pdf is read in a worker process (and a worker that crashes costs one
    call, not the tool), and the exe can start its own modules. Prints a line per check; 0 when all pass."""
    out = out or sys.stdout
    results = []

    def check(name, fn):
        try:
            got = fn()
            ok, detail = (got if isinstance(got, tuple) else (bool(got), ''))
        except KeyboardInterrupt:
            raise                                            # Ctrl-C stops the selftest, it is not one more failed check
        except (Exception, SystemExit) as ex:                # a missing library raises at import: that IS the finding
            ok, detail = False, '%s: %s' % (type(ex).__name__, ex)
        results.append(ok)
        print('%s  %s%s' % ('ok  ' if ok else 'FAIL', name, (' — ' + str(detail)) if detail else ''), file=out, flush=True)

    def every_module():
        import importlib, pkgutil, pxrd_review
        names = sorted(m.name for m in pkgutil.walk_packages(pxrd_review.__path__, prefix='pxrd_review.'))
        for n in names:
            importlib.import_module(n)
        missing = sorted(modules() - set(names))
        return (len(names) >= 30 and not missing, '%d modules%s' % (len(names), ('; not packed: ' + ', '.join(missing)) if missing else ''))

    def data_files():
        from pxrd_review import symops, bv_check, gd, mindat, spectro, bands
        here = os.path.dirname(os.path.abspath(symops.__file__))
        want = [symops._data_file(), bv_check.PARAM_FILE, gd.CONST_FILE, spectro.WINDOWS_FILE, bands.LIBRARY_FILE,
                os.path.join(here, 'data', 'ff_it92.json.gz'), os.path.join(here, 'data', 'mu_moka.json'),
                os.path.join(here, 'gui', 'index.html'), os.path.join(here, 'gui', 'spectra.html'),
                os.path.join(here, 'gui', 'static', 'app.js')]
        gone = [os.path.relpath(p, here) for p in want if not os.path.isfile(p)]
        seeds = [f for f in os.listdir(mindat.SEED_DIR) if f.startswith('mindat') and f.endswith('.json.gz')]
        if not seeds:
            gone.append('data/mindat*.json.gz (the bundled Mindat snapshot)')
        return (not gone, 'missing: ' + ', '.join(gone) if gone else '%d files' % (len(want) + len(seeds)))

    def mindat_offline():
        from pxrd_review import mindat
        rec = mindat.lookup('Quartz')
        return (bool(rec), 'Quartz found in the snapshot' if rec else 'the snapshot does not answer')

    def symmetry():
        from pxrd_review import symops
        sets = symops.lookup('P21/c')                         # one operator list per setting
        return (bool(sets) and len(sets[0]) == 4, 'P21/c: %s operators' % (len(sets[0]) if sets else 'no'))

    def word():
        import io, docx
        d = docx.Document()                                  # python-docx opens its own packaged template
        t = d.add_table(rows=1, cols=2); t.rows[0].cells[0].text = 'Mineral'; t.rows[0].cells[1].text = 'Testite'
        run = d.add_paragraph('a').runs[0]
        d.add_comment(run, text='selftest', author='pxrd', initials='px')   # the comments part has a template too
        buf = io.BytesIO(); d.save(buf); buf.seek(0)
        back = docx.Document(buf)
        return (back.tables[0].rows[0].cells[1].text == 'Testite', 'a table and a comment written and read back')

    def excel():
        import io, openpyxl
        wb = openpyxl.Workbook(); wb.active['A1'] = 1.5; wb.active['A2'] = '=A1*2'
        buf = io.BytesIO(); wb.save(buf); buf.seek(0)
        return (openpyxl.load_workbook(buf).active['A1'].value == 1.5, 'a workbook written and read back')

    def xml_guards():
        from pxrd_review import regression_check as R
        return (R._xxe_blocked() and R._zip_bomb_blocked(), 'an external entity is not resolved; an oversized part is not read')

    def pdf_worker():
        from pxrd_review import regression_check as R
        return (R._pdf_text_worker_isolated(), 'a pdf read in a worker process; a failed read comes back as the default')

    def pdf_crash():
        from pxrd_review.gui import _pdf_worker as PW
        # the worker is ended outright, not crashed: a real fault has the same effect on the pool (the process is gone
        # mid-call) but makes the operating system put a crash report on the screen
        got = PW.run(_end_worker, default='survived', timeout=60)
        from pxrd_review import regression_check as R
        return (got == 'survived' and R._pdf_text_worker_isolated(), 'a worker that crashes costs one call; the next pdf is read')

    def page():
        from pxrd_review.gui import review_gui as G
        c = G.app.test_client()
        keep = (G._ALLOWED_HOSTS, G._AUTH_TOKEN)
        G._ALLOWED_HOSTS, G._AUTH_TOKEN = set(), None
        try:
            a, b = c.get('/'), c.get('/static/app.js')
        finally:
            G._ALLOWED_HOSTS, G._AUTH_TOKEN = keep
        return (a.status_code == 200 and b.status_code == 200 and len(b.data) > 10000, 'the page and its script are served')

    def certificates():
        from pxrd_review import update as U
        import certifi
        U._ssl_context()
        return (os.path.isfile(certifi.where()), 'the certificate bundle is packed (nothing was fetched)')

    def relaunch():
        import subprocess
        from pxrd_review import paths as P
        env = dict(os.environ, PYTHONUTF8='1')
        r = subprocess.run(P.module_argv('pxrd_review.bands') + ['CaCO3'], capture_output=True, encoding='utf-8', errors='replace', timeout=120, env=env)
        if r.returncode != 0 or 'CO3' not in r.stdout:
            return (False, 'exit %s: %s' % (r.returncode, (r.stderr or r.stdout)[-300:]))
        if not P.frozen():
            return (True, 'a module started in a fresh process (not a frozen copy: the refusals are not tried)')
        refused = []
        # … and the form multiprocessing reserves, with something else on the end of it: it used to RUN
        tracker = 'from multiprocessing.resource_tracker import main;import sys;sys.exit(0)'
        for bad in (['-m', 'pip', '--version'], ['-m', 'http.server', '--help'], ['-c', 'print(1)'], ['-m', 'pxrd_review.exe'],
                    ['-B', '-S', '-I', '-c', tracker], ['--multiprocessing-fork', 'x=1;y']):
            r2 = subprocess.run([sys.executable] + bad, capture_output=True, encoding='utf-8', errors='replace', timeout=60, env=env)
            if r2.returncode != 2:
                refused.append('%s -> exit %s' % (' '.join(bad), r2.returncode))
        return (not refused, 'its own modules start; pip, http.server, -c and a borrowed multiprocessing command are refused' if not refused else 'NOT refused: ' + '; '.join(refused))

    def writable_home():
        from pxrd_review import paths as P
        import tempfile
        d = P.cache_dir(); os.makedirs(d, exist_ok=True)
        fd, p = tempfile.mkstemp(dir=d, suffix='.selftest'); os.close(fd); os.remove(p)
        inside = P.frozen() and os.path.abspath(d).startswith(os.path.abspath(os.path.dirname(sys.executable)) + os.sep)
        return (not inside, 'state is kept in %s%s' % (P.data_home(), ' — INSIDE the bundle: an unzip over it would lose it' if inside else ''))

    from pxrd_review import __version__, paths as P
    print('pxrd-review %s — selftest (%s)' % (__version__, 'frozen build' if P.frozen() else 'an ordinary install'), file=out, flush=True)
    for name, fn in (('every module imports', every_module), ('data files', data_files), ('Mindat snapshot, offline', mindat_offline),
                     ('space-group table', symmetry), ('Word documents', word), ('Excel workbooks', excel),
                     ('XML / zip guards', xml_guards), ('pdf worker', pdf_worker), ('pdf worker crash isolation', pdf_crash),
                     ('review window', page), ('TLS certificates', certificates), ('starts its own modules', relaunch),
                     ('state folder', writable_home)):
        check(name, fn)
    try:
        from pxrd_review.gui import _pdf_worker as PW
        PW.shutdown()
    except Exception:
        pass
    bad = results.count(False)
    print('%d checks, %s' % (len(results), 'all passed' if not bad else '%d FAILED' % bad), file=out, flush=True)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
