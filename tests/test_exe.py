"""The packaged build's front door (pxrd_review.exe) and what changes when the tool is frozen.

    python3 -m unittest tests.test_exe -v

What must hold: the exe starts the tool's own modules and NOTHING else (it is not a Python interpreter); a packaged
copy never runs pip (how it updates itself in place is tests.test_selfupdate's); the launcher runs a sub-command in
process there; and a pdf worker never outlives the tool, however the tool ended. The frozen binary itself is tried by
packaging/smoke.py on the build machine — here `paths.frozen` is patched.
"""
import contextlib, io, json, os, shutil, signal, subprocess, sys, tempfile, time, unittest
from unittest import mock

from pxrd_review import cli, exe, paths as P, update as U, __version__


def _quiet(fn, *a, **k):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = fn(*a, **k)
    return rc, out.getvalue(), err.getvalue()


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.argv = list(sys.argv)
        self.addCleanup(lambda: sys.argv.__setitem__(slice(None), self.argv))

    def test_only_the_launchers_own_modules_start(self):
        self.assertEqual(exe.modules(), set(cli.MODULE.values()))
        self.assertIn('pxrd_review.annotate_review', exe.modules())          # the GUI's Rerun
        self.assertIn('pxrd_review.gui.review_gui', exe.modules())           # the relaunch
        with mock.patch('runpy.run_module', side_effect=AssertionError('started')) as started:
            for bad in ('pip', 'http.server', 'venv', 'ensurepip', 'pxrd_review', 'pxrd_review.exe', 'pxrd_review.paths',
                        'pxrd_review.bands; import os', '../pxrd_review/bands', ''):
                rc, _, err = _quiet(exe.run_module, bad, [])
                self.assertEqual(rc, 2, bad)
                self.assertIn('only the tool', err)
            self.assertFalse(started.called)

    def test_interpreter_flags_are_refused(self):
        with mock.patch('runpy.run_module', side_effect=AssertionError('started')), mock.patch.object(cli, 'main', side_effect=AssertionError('launched')):
            for argv in (['-m'], ['-m', 'pip', 'install', 'x'], ['-c', 'print(1)'], ['-I', '-c', 'x'], ['-X', 'utf8'], ['-u', 'script.py']):
                rc, _, err = _quiet(exe.main, argv)
                self.assertEqual(rc, 2, argv)

    def test_a_module_runs_as_main_with_its_arguments(self):
        rc, out, _ = _quiet(exe.main, ['-m', 'pxrd_review.bands', 'CaCO3'])
        self.assertEqual(rc, 0)
        self.assertIn('CO3', out)

    def test_double_click_and_a_dropped_folder_open_the_window(self):
        seen = []
        self.addCleanup(setattr, cli, 'USE_CWD', True)
        with mock.patch.object(cli, 'main', side_effect=lambda: seen.append((list(sys.argv[1:]), cli.USE_CWD))):
            with tempfile.TemporaryDirectory() as d:
                d = os.path.realpath(d)
                _quiet(exe.main, [d])
                _quiet(exe.main, ['review', d])
                _quiet(exe.main, ['gui'])
                self.assertEqual(seen, [(['gui', d], True), (['review', d], True), (['gui'], True)])     # typed: the working folder counts
                _quiet(exe.main, [])
                self.assertEqual(seen[-1], (['gui'], False))                                           # double-clicked: it does not
                # a bare word is a COMMAND even when the folder it is typed in holds one of that name (a Review/ beside
                # the entries opened the window on it) — a dropped folder always arrives as a full path
                cwd = os.getcwd(); self.addCleanup(os.chdir, cwd); os.chdir(d)
                for word in ('review', 'tables', 'update', 'notes'):
                    os.mkdir(os.path.join(d, word))
                    _quiet(exe.main, [word])
                    self.assertEqual(seen[-1][0], [word], word)
                os.chdir(cwd)

    def test_a_modules_own_exit_code_comes_back(self):
        # the window's Rerun reads ok / failed from it: a failed annotate_review must not come back as 0
        with mock.patch('runpy.run_module', side_effect=SystemExit(7)):
            self.assertEqual(_quiet(exe.main, ['-m', 'pxrd_review.bands'])[0], 7)
        with mock.patch('runpy.run_module', side_effect=SystemExit('could not write the copy')):
            rc, _, err = _quiet(exe.main, ['-m', 'pxrd_review.annotate_review', 'x'])
            self.assertEqual(rc, 1); self.assertIn('could not write', err)
        with mock.patch('runpy.run_module', return_value={}):
            self.assertEqual(_quiet(exe.main, ['-m', 'pxrd_review.bands'])[0], 0)

    def test_a_double_click_never_looks_through_the_working_folder(self):
        # from the Finder the working folder is '/': the launcher must go straight to the remembered folder or the chooser
        self.addCleanup(setattr, cli, 'USE_CWD', True)
        cli.USE_CWD = False
        with mock.patch.object(cli, '_has_entry_docx', side_effect=AssertionError('looked through the working folder')), \
                mock.patch.object(cli, '_load', return_value={}):
            folder, rest = _quiet(cli._resolve_folder, 'gui', [])[0]
        self.assertIsNone(folder)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(cli, '_has_entry_docx', side_effect=AssertionError('looked')), \
                mock.patch.object(cli, '_load', return_value={'gui': d}):
            self.assertEqual(_quiet(cli._resolve_folder, 'gui', [])[0][0], d)                          # the remembered folder still opens

    def test_exit_codes_and_messages_come_back(self):
        with mock.patch.object(cli, 'main', side_effect=SystemExit('pxrd review: not a folder: x')):
            rc, _, err = _quiet(exe.main, ['review', 'x'])
        self.assertEqual(rc, 1); self.assertIn('not a folder', err)
        with mock.patch.object(cli, 'main', side_effect=SystemExit(3)):
            self.assertEqual(_quiet(exe.main, ['check'])[0], 3)
        with mock.patch.object(cli, 'main', side_effect=RuntimeError('boom')):
            rc, _, err = _quiet(exe.main, ['gui'])
        self.assertEqual(rc, 1); self.assertIn('boom', err)

    def test_a_failure_is_held_only_in_a_window_of_its_own(self):
        # (the stand-ins RECORD: _hold swallows what its key-press and its alert raise, so one that raised proved nothing)
        asked, alerts = [], []
        with mock.patch('builtins.input', side_effect=lambda *a: asked.append(a) or ''), \
                mock.patch.object(subprocess, 'run', side_effect=lambda *a, **k: alerts.append(a)):
            exe._hold(1); exe._hold(1, None, False); exe._hold(0, 'x.log', True); exe._hold(None, None, True)
            self.assertEqual((asked, alerts), ([], []))              # a success, or a console shared with a shell: nothing
            exe._hold(1, None, True)
            self.assertEqual((len(asked), alerts), (1, []))          # its own console: one key press, no alert
            exe._hold(3, '/tmp/pxrd.log', False)
            self.assertEqual(len(asked), 1); self.assertEqual(len(alerts), 1)      # no console at all (the macOS app): the alert names the log
            self.assertIn('/tmp/pxrd.log', alerts[0][0]); self.assertEqual(alerts[0][0][0], 'osascript')
        self.assertIsNone(exe._windowless_log([]))                   # not a packaged build: nothing is redirected
        self.assertFalse(exe._own_console() and os.name != 'nt')

    def test_the_frozen_entry_takes_only_multiprocessings_own_commands(self):
        # PyInstaller's freeze_support runs whatever follows -c when it merely STARTS like the resource tracker's line
        import importlib.util
        spec = importlib.util.spec_from_file_location('pxrd_entry', os.path.join(OneTool.ROOT, 'packaging', 'pxrd_entry.py'))
        entry = importlib.util.module_from_spec(spec); spec.loader.exec_module(entry)
        for ok in (['-B', '-S', '-I', '-c', 'from multiprocessing.resource_tracker import main;main(12)'], ['--multiprocessing-fork', 'tracker_fd=13', 'pipe_handle=21'],
                   ['--multiprocessing-fork', 'parent_pid=4321', 'pipe_handle=456'], [], ['gui', '/x'], ['-m', 'pxrd_review.bands', 'CaCO3']):
            self.assertIsNone(entry._foreign_command(ok), ok)
        for bad in (['-B', '-S', '-I', '-c', 'from multiprocessing.resource_tracker import main;import os'], ['-c', 'print(1)'],
                    ['-B', '-c', 'from multiprocessing.resource_tracker import main;main(1)', 'x'], ['x', '-c', 'from multiprocessing.resource_tracker import main;main(1)'],
                    ['--multiprocessing-fork', 'a=1;b'], ['gui', '--multiprocessing-fork', 'a=1'], ['--multiprocessing-fork']):
            self.assertIsNotNone(entry._foreign_command(bad), bad)

    def test_the_launcher_runs_in_process_when_frozen(self):
        ran = []
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(exe, 'run_module', side_effect=lambda m, a: ran.append((m, a)) or 0), \
                mock.patch.object(subprocess, 'run', side_effect=AssertionError('a child')), mock.patch.object(os, 'execv', side_effect=AssertionError('exec')), \
                mock.patch.dict(os.environ, {}, clear=False):
            sys.argv = ['pxrd', 'bands', 'CaCO3']
            with self.assertRaises(SystemExit) as ex:
                cli.main()
        self.assertEqual(ex.exception.code, 0)
        self.assertEqual(ran, [('pxrd_review.bands', ['CaCO3'])])


class DiskImage(unittest.TestCase):
    """`hdiutil create` is at times refused on a busy machine ("Resource busy"): tried again, said each time, and never
    a half-written image left under the release's name."""
    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('package_script', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'packaging', 'package.py'))
        self.P = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.P)
        self.tmp = tempfile.mkdtemp(); self.out = os.path.join(self.tmp, 'x.dmg')
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_with(self, answers):
        calls, naps = [], []
        def run(cmd, **kw):
            code, writes = answers[len(calls)]; calls.append(cmd)
            if writes:
                with open(self.out, 'w') as f:
                    f.write('image' if code == 0 else 'half')
            return mock.Mock(returncode=code, stderr='hdiutil: create failed - Resource busy\n' if code else '')
        err = io.StringIO()
        with mock.patch.object(self.P.sys, 'stderr', err):
            try:
                n = self.P.disk_image(['hdiutil', 'create', self.out], self.out, tries=3, wait=10, run=run, sleep=naps.append)
            except SystemExit as ex:
                n = ex
        return n, len(calls), naps, err.getvalue()

    def test_made_at_once(self):
        self.assertEqual(self.run_with([(0, True)])[:3], (1, 1, []))

    def test_refused_then_made(self):
        n, calls, naps, said = self.run_with([(1, True), (1, False), (0, True)])
        self.assertEqual((n, calls, naps), (3, 3, [10, 20])); self.assertEqual(said.count('Resource busy'), 2)     # each refusal is said
        with open(self.out) as f:
            self.assertEqual(f.read(), 'image')

    def test_refused_every_time_is_a_failure_and_leaves_no_file(self):
        n, calls, naps, said = self.run_with([(1, True), (1, True), (1, True)])
        self.assertIsInstance(n, SystemExit); self.assertIn('no disk image after 3 tries', str(n.code))
        self.assertEqual((calls, naps), (3, [10, 20])); self.assertFalse(os.path.exists(self.out))

    def test_an_exit_of_zero_with_no_image_is_not_believed(self):
        n, calls, _, said = self.run_with([(0, False), (0, True)])
        self.assertEqual((n, calls), (2, 2)); self.assertIn('no image written', said)


class Icon(unittest.TestCase):
    """One drawing, in the forms the builds and the window take (packaging/icons/make.py writes them)."""
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def read(self, *parts):
        with open(os.path.join(self.ROOT, *parts), 'rb') as f:
            return f.read()

    def test_the_files_are_what_each_system_reads(self):
        import struct
        icns = self.read('packaging', 'icons', 'xl-eyes.icns')
        self.assertEqual(icns[:4], b'icns'); self.assertEqual(struct.unpack('>I', icns[4:8])[0], len(icns))
        kinds, at = [], 8
        while at < len(icns):                                # every entry is a PNG, and the entries fill the file exactly
            kind, n = icns[at:at + 4].decode(), struct.unpack('>I', icns[at + 4:at + 8])[0]
            self.assertEqual(icns[at + 8:at + 16], b'\x89PNG\r\n\x1a\n', kind); kinds.append(kind); at += n
        self.assertEqual(at, len(icns)); self.assertIn('ic10', kinds); self.assertIn('icp4', kinds)    # 1024 px for the Finder, 16 px for a list
        ico = self.read('packaging', 'icons', 'xl-eyes.ico')
        reserved, kind, count = struct.unpack('<HHH', ico[:6])
        self.assertEqual((reserved, kind), (0, 1)); self.assertGreaterEqual(count, 5)
        for i in range(count):
            w, h, _, _, planes, bits, size, offset = struct.unpack('<BBBBHHII', ico[6 + 16 * i:22 + 16 * i])
            self.assertEqual(ico[offset:offset + 8], b'\x89PNG\r\n\x1a\n'); self.assertLessEqual(offset + size, len(ico))
        self.assertEqual(self.read('pxrd_review', 'gui', 'static', 'favicon.png')[:8], b'\x89PNG\r\n\x1a\n')

    def test_every_form_is_given_it(self):
        spec = self.read('packaging', 'pxrd.spec').decode('utf-8')
        self.assertIn("icon=os.path.join(ICONS, 'xl-eyes.icns')", spec); self.assertIn("icon=os.path.join(ICONS, 'xl-eyes.ico') if sys.platform == 'win32'", spec)
        self.assertNotIn('icon=None,', spec)
        self.assertIn('SetupIconFile=icons\\xl-eyes.ico', self.read('packaging', 'windows-installer.iss').decode('utf-8'))
        for page in ('index.html', 'spectra.html'):          # the browser tab of both windows — in the pip install as in a build
            self.assertIn('<link rel="icon" type="image/png" href="/static/favicon.png">', self.read('pxrd_review', 'gui', page).decode('utf-8'))


class OneTool(unittest.TestCase):
    """The packaged build and the command-line install are the same tool: what one can do the other can, and a change
    that would part them fails here, on every platform, before a build is made."""
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def _sources(self):
        pkg = os.path.join(self.ROOT, 'pxrd_review')
        for d, dirs, files in os.walk(pkg):
            dirs[:] = [x for x in dirs if x != '__pycache__']
            for fn in files:
                if fn.endswith('.py'):
                    with open(os.path.join(d, fn), encoding='utf-8') as f:
                        yield os.path.relpath(os.path.join(d, fn), pkg).replace(os.sep, '/'), f.read()

    def test_every_module_the_tool_starts_itself_can_start_in_a_packaged_build(self):
        # The tool starts its own modules through paths.module_argv(), and nowhere else. In an install any module starts;
        # a packaged build starts only exe.modules(): a new self-start of a module the launcher does not know would work
        # from pip and fail from xl-eyes.exe.
        import re
        started, uses = {}, set()
        for rel, text in self._sources():
            for m in re.finditer(r"""module_argv\(\s*['"]([\w.]+)['"]""", text):
                started.setdefault(m.group(1), []).append(rel)
            if re.search(r'sys\.(_base_)?executable', text):
                uses.add(rel)
        self.assertIn('pxrd_review.annotate_review', started)                # the scan sees the GUI's Rerun …
        self.assertIn('pxrd_review.gui.review_gui', started)                 # … and the relaunch after an update
        for mod, where in sorted(started.items()):
            for rel in where:
                if rel == 'cli.py' and mod == 'pxrd_review.exe':
                    continue             # `pxrd selftest` / `manifest`: a packaged build answers them in exe.main before cli is reached
                self.assertIn(mod, exe.modules(), '%s starts %s, which a packaged build refuses: add it to cli.MODULE or guard it with paths.frozen()' % (rel, mod))
        # every other way to start a Python (sys.executable with -m, -c, a script, a shell line) is a file on this short
        # list, each for a stated reason: a new one has to come here and say why it is not module_argv()
        allowed = {'paths.py':           'module_argv itself',
                   'update.py':          'pip (never when frozen: FrozenUpdate) and the folder beside the exe',
                   'selfupdate.py':      'where this copy IS (the folder a packaged build replaces itself in); what it starts is the NEW copy, by its own path',
                   'exe.py':             "selftest's probes of what the exe REFUSES",
                   'gui/review_gui.py':  'the exe stamps the GUI cache; no process is started with it'}
        self.assertEqual(sorted(uses - set(allowed)), [], 'sys.executable is used here: start a module with paths.module_argv(), or add the file above with its reason')

    def test_a_module_in_the_working_folder_is_never_imported(self):
        # the folder a command is typed in is a batch someone sent: `python -m` put it first on the import path
        with tempfile.TemporaryDirectory() as trap:
            marker = os.path.join(trap, 'IMPORTED')
            for name in ('json.py', 're.py', 'runpy.py', 'docx.py', 'sitecustomize.py'):
                with open(os.path.join(trap, name), 'w', encoding='utf-8') as f:
                    f.write('open(%r, "a").write(__name__ + "\\n")\n' % marker)
            env = dict(os.environ, PYTHONPATH=P.clean_pythonpath(self.ROOT), PXRD_NO_UPDATE_CHECK='1', PYTHONUTF8='1')
            r = subprocess.run(P.module_argv('pxrd_review.bands') + ['CaCO3'], cwd=trap, env=env, capture_output=True, encoding='utf-8', errors='replace', timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr[-400:]); self.assertIn('CO3', r.stdout)
            self.assertFalse(os.path.exists(marker), 'imported from the working folder: ' + (open(marker).read() if os.path.exists(marker) else ''))
            # and the module still runs as __main__ with its own arguments and exit code
            r = subprocess.run(P.module_argv('pxrd_review.update') + ['--no-such-flag'], cwd=trap, env=env, capture_output=True, encoding='utf-8', errors='replace', timeout=120)
            self.assertEqual(r.returncode, 2); self.assertIn('pxrd update', r.stderr)
        with mock.patch.dict(os.environ, {'PYTHONPATH': os.pathsep.join(['', '/a', ' ', '/b', ''])}):
            self.assertEqual(P.clean_pythonpath('/root'), os.pathsep.join(['/root', '/a', '/b']))      # an empty entry is "the current folder"
        with mock.patch.object(P, 'frozen', return_value=True):
            self.assertEqual(P.module_argv('pxrd_review.bands'), [sys.executable, '-m', 'pxrd_review.bands'])

    def test_selftest_and_manifest_run_as_a_process_of_their_own(self):
        # selftest starts pdf workers, and a worker re-imports the script it was started from: never in the launcher itself
        ran = []
        with mock.patch.object(subprocess, 'run', side_effect=lambda argv, **k: ran.append(argv) or mock.Mock(returncode=0)), \
                mock.patch.object(os, 'execv', side_effect=lambda exe_, argv: ran.append(argv) or (_ for _ in ()).throw(SystemExit(0))), \
                mock.patch.object(exe, 'selftest', side_effect=AssertionError('ran in the launcher')), mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.object(sys, 'argv', ['pxrd']):
            for sub in ('selftest', 'manifest'):
                sys.argv[:] = ['pxrd', sub]
                with self.assertRaises(SystemExit):
                    cli.main()
        self.assertEqual([a[-2:] for a in ran], [['pxrd_review.exe', 'selftest'], ['pxrd_review.exe', 'manifest']])
        self.assertTrue(all(a[0] == sys.executable and '-m' not in a for a in ran))    # started without the working folder on the path

    def test_the_manifest_names_what_the_tool_is(self):
        import hashlib, pkgutil, pxrd_review
        m = exe.manifest()
        self.assertEqual(m['version'], __version__)
        self.assertEqual(set(m['commands']), set(cli.MODULE) | {'selftest', 'manifest'})
        # EVERY module, as a walk of the package finds them — not a list the function chose
        self.assertEqual(m['modules'], ['pxrd_review'] + sorted(x.name for x in pkgutil.walk_packages(pxrd_review.__path__, prefix='pxrd_review.')))
        self.assertIn('GET /api/entries', m['routes']); self.assertIn('POST /api/rerun', m['routes'])
        # every data file, by its CONTENT
        pkg = os.path.join(self.ROOT, 'pxrd_review')
        for f in ('gui/index.html', 'gui/static/app.js', 'data/symops.json.gz', 'data/bvparm2020.cif'):
            with open(os.path.join(pkg, *f.split('/')), 'rb') as fh:
                self.assertEqual(m['files'].get(f), hashlib.sha256(fh.read()).hexdigest(), f)
        tracked = subprocess.run(['git', '-C', self.ROOT, 'ls-files', 'pxrd_review'], capture_output=True, text=True)
        if tracked.returncode == 0 and tracked.stdout.strip():
            want = sorted(l[len('pxrd_review/'):] for l in tracked.stdout.splitlines() if not l.endswith('.py'))
            self.assertEqual(sorted(f for f in m['files'] if f in want), want)                 # none of the shipped files is left out
        self.assertFalse(m['frozen'])
        self.assertFalse([f for f in m['files'] if f.endswith(('.py', '.pyc'))])
        # the code: one digest of every .py, that moves when a line of any module does
        self.assertEqual(m['code'], exe.source_digest(pkg)); self.assertRegex(m['code'], r'^[0-9a-f]{64}$')
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, 'sub'))
            for rel, text in (('a.py', 'x = 1\n'), ('sub/b.py', 'y = 2\n'), ('data.json', '{}')):
                with open(os.path.join(d, *rel.split('/')), 'w') as fh:
                    fh.write(text)
            one = exe.source_digest(d)
            with open(os.path.join(d, 'data.json'), 'w') as fh:
                fh.write('{"changed": 1}')
            self.assertEqual(exe.source_digest(d), one)                                        # data is not code
            with open(os.path.join(d, 'sub', 'b.py'), 'w') as fh:
                fh.write('y = 3\n')
            self.assertNotEqual(exe.source_digest(d), one)
        self.assertEqual(os.path.realpath(m['package']), os.path.realpath(pkg))
        self.assertEqual(set(m['libraries']), set(exe.LIBRARIES))

    @unittest.skipIf(sys.version_info < (3, 11), 'tomllib')
    def test_every_data_file_is_shipped_by_the_wheel_and_so_by_the_packaged_build(self):
        # pyproject's package-data is what pip installs AND what packaging/pxrd.spec packs (it reads the same table):
        # a data file the code uses that no pattern there covers would be in a checkout and in neither of the two
        import fnmatch, tomllib
        with open(os.path.join(self.ROOT, 'pyproject.toml'), 'rb') as f:
            pd = tomllib.load(f)['tool']['setuptools']['package-data']
        pats = []
        for package, globs in pd.items():
            prefix = package.split('.', 1)[1].replace('.', '/') + '/' if '.' in package else ''
            pats += [prefix + g for g in globs]
        covered = lambda rel: any(fnmatch.fnmatch(rel, p) and rel.count('/') == p.count('/') for p in pats)
        tracked = subprocess.run(['git', '-C', self.ROOT, 'ls-files', 'pxrd_review'], capture_output=True, text=True)
        if tracked.returncode != 0 or not tracked.stdout.strip():
            self.skipTest('not a git checkout')
        files = [l[len('pxrd_review/'):] for l in tracked.stdout.splitlines() if not l.endswith('.py')]
        self.assertGreater(len(files), 10)
        self.assertEqual([f for f in files if not covered(f)], [], 'tracked under pxrd_review/ and shipped by no package-data pattern')

    def test_the_version_is_one_number(self):
        # pyproject.toml names the wheel, __init__ is what the tool says and what an update is compared with: a release
        # bumped in one and not the other ships a wheel the updater takes for another version
        import re
        with open(os.path.join(self.ROOT, 'pyproject.toml'), encoding='utf-8') as f:
            m = re.search(r'^version\s*=\s*["\']([^"\']+)', f.read(), re.M)
        self.assertEqual(m.group(1), __version__)
        self.assertRegex(__version__, r'^\d+\.\d+\.\d+((a|b|rc)\d+)?$')         # what vtuple and the release gate can order

    def test_the_dev_launcher_is_guarded(self):
        # every call at the top level of the script is under `if __name__ == '__main__':` — a worker re-imports it
        import ast
        with open(os.path.join(self.ROOT, 'pxrd'), encoding='utf-8') as f:
            tree = ast.parse(f.read())
        loose = [n for n in tree.body if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and getattr(n.value.func, 'id', '') == 'main']
        self.assertEqual(loose, [], 'main() is called outside the guard')
        guards = [n for n in tree.body if isinstance(n, ast.If) and '__main__' in ast.dump(n.test)]
        self.assertEqual(len(guards), 1)
        self.assertTrue(any(isinstance(x, ast.Expr) and isinstance(x.value, ast.Call) and getattr(x.value.func, 'id', '') == 'main' for x in guards[0].body))


class FrozenUpdate(unittest.TestCase):
    """A packaged build never pips, and main is not 'newer' for it; its download is named per system. How it updates
    itself in place is tests.test_selfupdate's."""
    RELEASE = {'tag_name': 'v99.0.0', 'html_url': 'https://github.com/x/releases/tag/v99.0.0', 'assets': [
        {'name': 'pxrd_review-99.0.0-py3-none-any.whl', 'browser_download_url': 'https://dl/whl'},
        {'name': 'xl-eyes-99.0.0-windows-x64.zip', 'browser_download_url': 'https://dl/win.zip'},
        {'name': 'xl-eyes-99.0.0-windows-x64-setup.exe', 'browser_download_url': 'https://dl/setup.exe'},
        {'name': 'xl-eyes-99.0.0-macos-arm64.dmg', 'browser_download_url': 'https://dl/arm.dmg'},
        {'name': 'xl-eyes-99.0.0-macos-x86_64.dmg', 'browser_download_url': 'https://dl/intel.dmg'}]}

    def fetch(self, main='99.9.9', release=None):
        rel = self.RELEASE if release is None else release
        def f(url, timeout=None):
            if url == U.MAIN_INIT: return '__version__ = "%s"\n' % main
            if url == U.RELEASE_API: return json.dumps(rel)
            raise OSError(url)
        return f

    def test_the_download_is_named_per_system(self):
        self.assertEqual(U.bundle_suffixes('win32'), ('-windows-x64-setup.exe', '-windows-x64.zip'))
        self.assertEqual(U.bundle_suffixes('darwin', 'arm64'), ('-macos-arm64.dmg',))
        self.assertEqual(U.bundle_suffixes('darwin', 'x86_64'), ('-macos-x86_64.dmg',))
        self.assertEqual(U.bundle_suffixes('linux'), ())
        for plat, machine, want in (('win32', 'AMD64', 'https://dl/setup.exe'), ('darwin', 'arm64', 'https://dl/arm.dmg'), ('darwin', 'x86_64', 'https://dl/intel.dmg')):
            with mock.patch.object(U.sys, 'platform', plat), mock.patch('platform.machine', return_value=machine):
                self.assertEqual(U.check(self.fetch())['bundle'], want)
        with mock.patch.object(U.sys, 'platform', 'win32'):                   # no installer attached: the zip
            rel = dict(self.RELEASE, assets=[a for a in self.RELEASE['assets'] if 'setup' not in a['name']])
            self.assertEqual(U.check(self.fetch(release=rel))['bundle'], 'https://dl/win.zip')

    def test_main_is_not_newer_for_a_packaged_build(self):
        old = {'tag_name': 'v0.0.1', 'assets': []}
        with mock.patch.object(U, 'checkout', return_value='/a/checkout'):
            self.assertTrue(U.check(self.fetch(release=old))['newer'])                          # a git checkout: it follows main
        with mock.patch.object(U, 'checkout', return_value=None):
            self.assertFalse(U.check(self.fetch(release=old))['newer'])                         # an install: the release alone
        with mock.patch.object(P, 'frozen', return_value=True):
            r = U.check(self.fetch(release=old))
            self.assertEqual((r['newer'], r['newest']), (False, '0.0.1'))                       # packaged: the release alone
            r = U.check(self.fetch(main='0.0.1'))
            self.assertEqual((r['newer'], r['newest']), (True, '99.0.0'))

    def test_the_window_route_never_pips(self):
        # POST /api/update on a packaged build with a newer release on offer: the build's own update is started
        # (selfupdate.stage) — no pip, no helper script — and a stage that fails leaves the tool running
        from pxrd_review.gui import review_gui as G
        from pxrd_review import selfupdate as S
        saved = dict(U._run); self.addCleanup(lambda: U._run.update(saved))
        U._run.update(state='idle', log='', rc=None, how=None)
        keep = (G._ALLOWED_HOSTS, G._AUTH_TOKEN); G._ALLOWED_HOSTS, G._AUTH_TOKEN = set(), None
        self.addCleanup(lambda: setattr(G, '_ALLOWED_HOSTS', keep[0]) or setattr(G, '_AUTH_TOKEN', keep[1]))
        status = {'status': 'done', 'installed': '0.1.0', 'checkout': None, 'frozen': True, 'result': {'newer': True, 'newest': '99.0.0'}}
        def refuses(info, say=None):
            raise S.UpdateError('the latest release lists no build for this system to update from')
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(G.UPD, 'status', return_value=status), mock.patch.object(S, 'stage', side_effect=refuses) as stage, \
                mock.patch.object(U, 'check', return_value={'update': None}), \
                mock.patch.object(U.subprocess, 'run', side_effect=AssertionError('ran')), mock.patch.object(U.subprocess, 'Popen', side_effect=AssertionError('spawned')), \
                mock.patch.object(U.os, '_exit', side_effect=AssertionError('exit')):
            r = G.app.test_client().post('/api/update')
            self.assertEqual(r.status_code, 200); self.assertEqual(r.get_json()['how'], 'download')
            for _ in range(200):
                if U.run_status()['state'] != 'running':
                    break
                time.sleep(0.02)
        stage.assert_called_once()
        got = U.run_status()
        self.assertEqual((got['state'], got['how']), ('failed', 'download')); self.assertIn('no build for this system', got['log'])

    def test_the_download_matches_the_form_that_is_running(self):
        # an installed Windows copy has its uninstaller beside it and is offered the installer; an unzipped one, the zip
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(U.sys, 'platform', 'win32'):
            with mock.patch.object(U, '_beside_exe', return_value=['xl-eyes.exe', '_internal', 'unins000.exe', 'unins000.dat']):
                self.assertEqual(U.check(self.fetch())['bundle'], 'https://dl/setup.exe')
            with mock.patch.object(U, '_beside_exe', return_value=['xl-eyes.exe', '_internal', 'READ ME FIRST.txt']):
                self.assertEqual(U.check(self.fetch())['bundle'], 'https://dl/win.zip')
                only_setup = dict(self.RELEASE, assets=[a for a in self.RELEASE['assets'] if not a['name'].endswith('.zip')])
                self.assertEqual(U.check(self.fetch(release=only_setup))['bundle'], 'https://dl/setup.exe')   # the other form rather than none
            none = dict(self.RELEASE, assets=[a for a in self.RELEASE['assets'] if 'windows' not in a['name']])
            self.assertIsNone(U.check(self.fetch(release=none))['bundle'])
            nourl = dict(self.RELEASE, assets=[{'name': 'xl-eyes-99.0.0-windows-x64.zip'}])
            self.assertIsNone(U.check(self.fetch(release=nourl))['bundle'])                      # an asset without an address is no download

    def test_the_command_line_names_the_download_where_it_cannot_update(self):
        from pxrd_review import selfupdate as S
        info = lambda: dict(U.check(self.fetch()))
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(U.sys, 'platform', 'win32'), \
                mock.patch.object(U, '_beside_exe', return_value=['unins000.exe']), mock.patch.object(S, 'why_not', return_value='the folder this copy is in cannot be written to'), \
                mock.patch.object(S, 'stage', side_effect=AssertionError('staged')):
            got = info()
            with mock.patch.object(U, 'check', return_value=got), mock.patch.object(U.subprocess, 'call', side_effect=AssertionError('pip')), \
                    mock.patch.object(U.subprocess, 'Popen', side_effect=AssertionError('pip in a window')):
                for argv, want in (([], 3), (['--force'], 3), (['--release'], 3)):
                    rc, out, _ = _quiet(U.main, argv)
                    self.assertEqual(rc, want, argv)
                    self.assertIn('https://dl/setup.exe', out); self.assertIn('cannot be written', out)   # the reason, and the installer an installed copy is replaced by
                rc, out, _ = _quiet(U.main, ['--check'])
                self.assertEqual(rc, 1); self.assertIn('NEWER', out)
            with mock.patch.object(U, 'check', return_value=dict(got, newer=False, newest=__version__)), mock.patch.object(U.subprocess, 'call', side_effect=AssertionError('pip')):
                for argv in ([], ['--check'], ['--main']):
                    rc, out, _ = _quiet(U.main, argv)
                    self.assertEqual(rc, 0, argv); self.assertIn('up to date', out)          # up to date and --check: 0, never "newer"
            with mock.patch.object(U, 'check', return_value=dict(got, bundle=None)), mock.patch.object(U.subprocess, 'call', side_effect=AssertionError('pip')):
                rc, out, _ = _quiet(U.main, [])
                self.assertIn(got['release_url'], out)                                         # no file for this system: the release's page


@unittest.skipIf(os.name == 'nt', 'the liveness probe is POSIX (os.kill(pid, 0)); packaging/smoke.py checks Windows on the build')
class WorkersFollowTheTool(unittest.TestCase):
    def test_a_killed_tool_leaves_no_pdf_worker(self):
        # a stand-in tool: starts the pool, says which process its worker is, and waits — then it is killed outright,
        # as a closed window or a Force Quit ends it: no shutdown code runs
        code = ('import os, sys, time\n'
                'from pxrd_review.gui import _pdf_worker as PW\n'
                'if __name__ == "__main__":\n'
                '    print(PW.run(os.getpid), flush=True)\n'
                '    time.sleep(120)\n')
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = dict(os.environ, PYTHONPATH=root + os.pathsep + os.environ.get('PYTHONPATH', ''))
        p = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env, cwd=root)
        try:
            worker = int(p.stdout.readline().strip())
            self.assertNotEqual(worker, p.pid)
            os.kill(worker, 0)                                   # alive, and idle
            p.kill(); p.wait(20)
            def alive(pid):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    return False
                except PermissionError:
                    return True
                # exited but not yet collected (no init to reap it, in a container): gone, not alive
                st = subprocess.run(['ps', '-o', 'stat=', '-p', str(pid)], capture_output=True, text=True).stdout.strip()
                return not st.startswith('Z') if st else False
            gone = False
            for _ in range(60):
                if not alive(worker):
                    gone = True; break
                time.sleep(0.25)
            if not gone:
                os.kill(worker, signal.SIGKILL)
            self.assertTrue(gone, 'the pdf worker outlived the tool that started it')
        finally:
            if p.poll() is None:
                p.kill()
            p.wait(20)
            p.stdout.close()

    def test_the_pool_of_one_follows_the_tool_too(self):
        # a call retried after a crash runs in a pool of its own: its worker must carry the same watch
        from pxrd_review.gui import _pdf_worker as PW
        made = []
        class Pool:
            def __init__(self, **kw): made.append(kw)
            def submit(self, fn, *a): raise RuntimeError('not run here')
            def shutdown(self, **kw): pass
            _processes = {}
        with mock.patch.object(PW, 'ProcessPoolExecutor', Pool):
            self.assertEqual(PW._run_alone(os.getpid, (), 'default', 5), 'default')
        self.assertIs(made[0].get('initializer'), PW._follow_parent)


if __name__ == '__main__':
    unittest.main()
