"""The packaged build's front door (pxrd_review.exe) and what changes when the tool is frozen.

    python3 -m unittest tests.test_exe -v

What must hold: the exe starts the tool's own modules and NOTHING else (it is not a Python interpreter); a packaged
copy never runs pip or restarts itself for an "update" — it names the download; the launcher runs a sub-command in
process there; and a pdf worker never outlives the tool, however the tool ended. The frozen binary itself is tried by
packaging/smoke.py on the build machine — here `paths.frozen` is patched.
"""
import contextlib, io, json, os, signal, subprocess, sys, tempfile, time, unittest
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
                _quiet(exe.main, [d])
                _quiet(exe.main, ['review', d])
                _quiet(exe.main, ['gui'])
                self.assertEqual(seen, [(['gui', d], True), (['review', d], True), (['gui'], True)])     # typed: the working folder counts
                _quiet(exe.main, [])
                self.assertEqual(seen[-1], (['gui'], False))                                           # double-clicked: it does not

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

    def test_nothing_is_held_or_logged_outside_a_frozen_build(self):
        with mock.patch('builtins.input', side_effect=AssertionError('asked for a key')), mock.patch.object(subprocess, 'run', side_effect=AssertionError('alert')):
            exe._hold(1); exe._hold(0, 'x.log')
        self.assertIsNone(exe._windowless_log([]))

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


class OneTool(unittest.TestCase):
    """The packaged build and the command-line install are the same tool: what one can do the other can, and a change
    that would part them fails here, on every platform, before a build is made."""
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def test_every_module_the_tool_starts_itself_can_start_in_a_packaged_build(self):
        # `sys.executable -m <module>` works in an install for any module; in a packaged build only for exe.modules().
        # A new self-invocation of a module the launcher does not know would work from pip and fail from xl-eyes.exe.
        import re
        found = {}
        pkg = os.path.join(self.ROOT, 'pxrd_review')
        for d, dirs, files in os.walk(pkg):
            dirs[:] = [x for x in dirs if x != '__pycache__']
            for fn in files:
                if fn.endswith('.py'):
                    with open(os.path.join(d, fn), encoding='utf-8') as f:
                        for m in re.finditer(r"""sys\.executable\s*,\s*['"]-m['"]\s*,\s*(['"]([\w.]+)['"]|[\w.\[\]' ]+)""", f.read()):
                            found.setdefault(m.group(2) or m.group(1).strip(), []).append(fn)
        self.assertIn('pxrd_review.annotate_review', found)                  # the scan sees the GUI's Rerun
        # the two that never run in a packaged build: the launcher's own spawn (frozen, it runs the module in process —
        # test_the_launcher_runs_in_process_when_frozen) and pip (FrozenUpdate: a packaged build installs nothing)
        guarded = {('cli.py', None), ('update.py', 'pip')}
        for mod, where in sorted(found.items()):
            for fn in where:
                if (fn, None) in guarded or (fn, mod) in guarded:
                    continue
                self.assertIn(mod, exe.modules(), '%s starts `-m %s`, which a packaged build refuses: add it to cli.MODULE or guard it with paths.frozen()' % (fn, mod))

    def test_selftest_and_manifest_run_as_a_process_of_their_own(self):
        # selftest starts pdf workers, and a worker re-imports the script it was started from: never in the launcher itself
        ran = []
        with mock.patch.object(subprocess, 'run', side_effect=lambda argv, **k: ran.append(argv) or mock.Mock(returncode=0)), \
                mock.patch.object(os, 'execv', side_effect=lambda exe_, argv: ran.append(argv) or (_ for _ in ()).throw(SystemExit(0))), \
                mock.patch.object(exe, 'selftest', side_effect=AssertionError('ran in the launcher')), mock.patch.dict(os.environ, {}, clear=False):
            for sub in ('selftest', 'manifest'):
                sys.argv = ['pxrd', sub]
                with self.assertRaises(SystemExit):
                    cli.main()
        self.assertEqual([a[1:] for a in ran], [['-m', 'pxrd_review.exe', 'selftest'], ['-m', 'pxrd_review.exe', 'manifest']])

    def test_the_manifest_names_what_the_tool_is(self):
        m = exe.manifest()
        self.assertEqual(m['version'], __version__)
        self.assertEqual(set(m['commands']), set(cli.MODULE) | {'selftest', 'manifest'})
        for mod in exe.modules() | {'pxrd_review.exe', 'pxrd_review.paths'}:
            self.assertIn(mod, m['modules'])
        self.assertIn('GET /api/entries', m['routes']); self.assertIn('POST /api/rerun', m['routes'])
        for f in ('gui/index.html', 'gui/static/app.js', 'data/symops.json.gz', 'data/bvparm2020.cif'):
            self.assertRegex(m['files'].get(f, ''), r'^[0-9a-f]{64}$', f)
        self.assertFalse(m['frozen'])
        self.assertFalse([f for f in m['files'] if f.endswith(('.py', '.pyc'))])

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
        with open(os.path.join(self.ROOT, 'pxrd'), encoding='utf-8') as f:
            self.assertIn("if __name__ == '__main__':", f.read())


class FrozenUpdate(unittest.TestCase):
    """A packaged build is replaced by a download: never pip, never a restart, and main is not 'newer' for it."""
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
        self.assertTrue(U.check(self.fetch(release=old))['newer'])                              # a git checkout (this one): it follows main
        with mock.patch.object(P, 'frozen', return_value=True):
            r = U.check(self.fetch(release=old))
            self.assertEqual((r['newer'], r['newest']), (False, '0.0.1'))                       # packaged: the release alone
            r = U.check(self.fetch(main='0.0.1'))
            self.assertEqual((r['newer'], r['newest']), (True, '99.0.0'))

    def test_update_now_installs_nothing(self):
        saved = dict(U._run)
        self.addCleanup(lambda: U._run.update(saved))
        U._run.update(state='idle', log='', rc=None, how=None)
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(U.subprocess, 'run', side_effect=AssertionError('ran')), \
                mock.patch.object(U.subprocess, 'Popen', side_effect=AssertionError('spawned')), mock.patch.object(U.os, '_exit', side_effect=AssertionError('exit')), \
                mock.patch.object(U.threading, 'Thread', side_effect=AssertionError('worked')):
            r = U.gui_update(['folder'], {'PXRD_GUI_TOKEN': 't'})
            st = U.status()
        self.assertEqual((r['state'], r['how']), ('failed', 'download'))
        self.assertIn(U.RELEASES_URL, r['log'])
        self.assertTrue(st['frozen']); self.assertIsNone(st['checkout'])
        self.assertNotIn('pip', st['pip']); self.assertEqual(st['command'], U.RELEASES_URL)
        self.assertNotIn('frozen', U.status())                                 # an ordinary install says nothing of it

    def test_the_command_line_names_the_download(self):
        info = lambda: dict(U.check(self.fetch()))
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(U.sys, 'platform', 'win32'):
            got = info()
            with mock.patch.object(U, 'check', return_value=got), mock.patch.object(U.subprocess, 'call', side_effect=AssertionError('pip')), \
                    mock.patch.object(U.subprocess, 'Popen', side_effect=AssertionError('pip in a window')):
                for argv, want in (([], 0), (['--check'], 1), (['--force'], 0), (['--release'], 0)):
                    rc, out, _ = _quiet(U.main, argv)
                    self.assertEqual(rc, want, argv)
                    self.assertIn('https://dl/setup.exe', out); self.assertIn('packaged build', out)
                    self.assertNotIn('installing', out)
            with mock.patch.object(U, 'check', return_value=dict(got, newer=False, newest=__version__)), mock.patch.object(U.subprocess, 'call', side_effect=AssertionError('pip')):
                rc, out, _ = _quiet(U.main, ['--force'])
                self.assertEqual(rc, 0); self.assertIn('up to date', out)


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
            gone = False
            for _ in range(60):
                try:
                    os.kill(worker, 0)
                except ProcessLookupError:
                    gone = True; break
                except PermissionError:
                    pass
                time.sleep(0.25)
            if not gone:
                os.kill(worker, signal.SIGKILL)
            self.assertTrue(gone, 'the pdf worker outlived the tool that started it')
        finally:
            if p.poll() is None:
                p.kill()
            p.stdout.close()


if __name__ == '__main__':
    unittest.main()
