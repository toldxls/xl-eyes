"""pxrd_review.update — version comparison, the GitHub check (with a stand-in fetch), the pip line.

    python3 -m unittest tests.test_update -v
"""
import json, unittest

from pxrd_review import update as U, __version__


class Versions(unittest.TestCase):
    def test_vtuple_and_newer(self):
        self.assertEqual(U.vtuple('v0.3.4'), (0, 3, 4))
        self.assertEqual(U.vtuple('0.5.1+dirty'), (0, 5, 1))
        self.assertTrue(U.newer('0.10.0', '0.9.9')); self.assertFalse(U.newer('0.5.1', '0.5.1'))
        # a release candidate comes BEFORE its release, and after the release before it
        self.assertTrue(U.newer('0.23.0', '0.23.0rc1')); self.assertFalse(U.newer('0.23.0rc1', '0.23.0'))
        self.assertTrue(U.newer('0.23.0rc2', '0.23.0rc1')); self.assertTrue(U.newer('0.23.0rc1', '0.22.1'))
        self.assertTrue(U.newer('v0.23.0', '0.23.0b3')); self.assertFalse(U.newer('', '0.1.0')); self.assertTrue(U.newer('0.5.1+dirty', '0.5.0'))
        self.assertEqual(U.parse_init('# x\n__version__ = "0.5.2"\n'), '0.5.2')
        self.assertIsNone(U.parse_init('nothing here'))

    def test_check_with_a_stand_in_network(self):
        release = {'tag_name': 'v0.3.4', 'html_url': 'https://github.com/x/releases/tag/v0.3.4',
                   'assets': [{'name': 'pxrd_review-0.3.4-py3-none-any.whl', 'browser_download_url': 'https://dl/whl'},
                              {'name': 'SHA256SUMS.txt', 'browser_download_url': 'https://dl/sums'}]}
        def fetch(url, timeout=None):
            if url == U.MAIN_INIT: return '__version__ = "9.9.9"\n'
            if url == U.RELEASE_API: return json.dumps(release)
            if url == 'https://dl/sums': return 'ab' * 32 + '  pxrd_review-0.3.4-py3-none-any.whl\n'
            raise AssertionError(url)
        r = U.check(fetch)
        self.assertEqual((r['installed'], r['main'], r['release'], r['newest'], r['newer']), (__version__, '9.9.9', '0.3.4', '9.9.9', True))
        self.assertEqual((r['wheel'], r['sha256']), ('https://dl/whl', 'ab' * 32))
        self.assertIsNone(r['error'])
        self.assertTrue(U.pip_command('release', r)[-1].endswith('#sha256=' + 'ab' * 32))
        self.assertTrue(U.pip_command(info=r)[-1].startswith('https://dl/whl'))         # the release's wheel is the default
        self.assertEqual(U.pip_command('main')[-1], U.MAIN_ZIP)                         # main only when asked for by name
        self.assertIsNone(U.pip_command())                                              # no release known: nothing to run, never main instead
        # an INSTALLED copy follows the latest release: main being ahead is not an update for it (a checkout follows main)
        saved = U.checkout
        try:
            U.checkout = lambda: None
            r2 = U.check(fetch)
            self.assertEqual((r2['newest'], r2['newer'], r2['main']), ('0.3.4', False, '9.9.9'))
        finally:
            U.checkout = saved
        # offline: no exception, the error is stated, nothing is "newer"
        def down(url, timeout=None):
            raise OSError('no network')
        r = U.check(down)
        self.assertFalse(r['newer']); self.assertIn('no network', r['error']); self.assertIsNone(r['newest'])
        # main unreachable but the release answers: still a verdict
        def half(url, timeout=None):
            if url == U.RELEASE_API: return json.dumps({'tag_name': 'v0.0.1', 'assets': []})
            raise OSError('no')
        r = U.check(half)
        self.assertEqual((r['newest'], r['newer'], r['error']), ('0.0.1', False, None))

    def test_cli_never_installs_when_nothing_is_newer(self):
        import io, contextlib
        calls = []
        saved = (U.check, U.subprocess.call)
        try:
            U.check = lambda fetch=None: {'installed': __version__, 'main': '0.0.1', 'release': None, 'release_url': U.RELEASES_URL,
                                          'wheel': None, 'sha256': None, 'newest': '0.0.1', 'newer': False, 'error': None}
            U.subprocess.call = lambda cmd: calls.append(cmd) or 0
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = U.main([])                                   # a bare `pxrd update`: on this checkout, a git pull, never pip
            self.assertEqual(rc, 0)
            self.assertEqual([c[:2] for c in calls], [['git', '-C']])
            self.assertNotIn('pip', ' '.join(' '.join(c) for c in calls))
            calls.clear()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = U.main(['--check'])
            self.assertEqual((rc, calls), (0, []))
        finally:
            U.check, U.subprocess.call = saved

    def test_gui_pull_that_changes_nothing_does_not_restart(self):
        # a checkout already at its upstream: git pull says "Already up to date", HEAD stays put —
        # the server must NOT relaunch itself (it once restarted on every Pull now)
        import types
        popens, exits = [], []
        saved = (U.subprocess.run, U.subprocess.Popen, U.os._exit, U.time.sleep)
        wait = saved[3]                                        # the real sleep, for polling the worker thread
        try:
            def run(cmd, **kw):
                if cmd[-1] == 'HEAD':
                    return types.SimpleNamespace(returncode=0, stdout='abc123\n', stderr='')
                return types.SimpleNamespace(returncode=0, stdout='Already up to date.\n', stderr='')
            U.subprocess.run = run
            U.subprocess.Popen = lambda *a, **k: popens.append(a)
            U.os._exit = lambda rc: exits.append(rc)
            U.time.sleep = lambda s: None
            with U._run_lock:
                U._run.update(state='idle', log='', rc=None, how=None)
            U.gui_update([], {})
            for _ in range(200):
                st = U.run_status()
                if st['state'] not in ('running', 'idle'):
                    break
                wait(0.01)
            self.assertEqual((st['state'], st['how'], st['rc']), ('current', 'git pull', 0))
            self.assertIn('Already up to date', st['log'])
            self.assertEqual((popens, exits), ([], []))
            # and a pull that moves HEAD restarts (the helper is started, the process exits)
            heads = iter(['abc123\n', 'def456\n'])
            def run2(cmd, **kw):
                if cmd[-1] == 'HEAD':
                    return types.SimpleNamespace(returncode=0, stdout=next(heads), stderr='')
                return types.SimpleNamespace(returncode=0, stdout='Updating abc123..def456\n', stderr='')
            U.subprocess.run = run2
            with U._run_lock:
                U._run.update(state='idle', log='', rc=None, how=None)
            U.gui_update([], {})
            for _ in range(200):
                st = U.run_status()
                if st['state'] not in ('running', 'idle'):
                    break
                wait(0.01)
            self.assertEqual(st['state'], 'restarting')
            self.assertEqual((len(popens), exits), (1, [0]))
        finally:
            U.subprocess.run, U.subprocess.Popen, U.os._exit, U.time.sleep = saved
            with U._run_lock:
                U._run.update(state='idle', log='', rc=None, how=None)

    def test_checkout_is_recognised(self):
        # this test runs from the repository: update must point at git pull, not pip
        import os
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))       # the folder tests/ sits in, whatever it is called
        if not os.path.exists(os.path.join(here, '.git')):
            self.skipTest('not run from a git checkout')
        self.assertTrue(U.checkout() and os.path.samefile(U.checkout(), here))
        st = U.status()
        self.assertEqual(st['command'], 'pxrd update'); self.assertIn('git -C', st['pip']); self.assertEqual(st['checkout'], U.checkout())


class ByHand(unittest.TestCase):
    """The upgrade spelled out for a terminal, and what `--release` compares and reports. Nothing is installed and
    nothing is fetched: the check and the pip call are stand-ins."""
    def test_the_line_to_paste_starts_with_python(self):
        self.assertEqual(U.by_hand(None, 'main'), 'python -m pip install --upgrade "%s"' % U.MAIN_ZIP)
        info = {'wheel': 'https://dl/pxrd_review-0.3.4-py3-none-any.whl', 'sha256': 'ab' * 32}
        line = 'python -m pip install --upgrade "https://dl/pxrd_review-0.3.4-py3-none-any.whl#sha256=%s"' % ('ab' * 32)
        self.assertEqual(U.by_hand(None, 'release', info), line)
        self.assertEqual(U.by_hand(None, info=info), line)                         # the release is the default
        self.assertIn(U.RELEASES_URL, U.by_hand(None)); self.assertNotIn('main.zip', U.by_hand(None))   # not known yet: where to find it, never main
        self.assertEqual(U.by_hand('/some/checkout'), 'git -C "/some/checkout" pull --ff-only')
        saved = U.checkout
        try:
            U.checkout = lambda: None                              # a pip install, not a checkout
            with U._lock:
                keep = U._state['result']; U._state['result'] = info
            try:
                self.assertEqual(U.status()['pip'], line)          # the chip spells out the release's line
            finally:
                with U._lock:
                    U._state['result'] = keep
        finally:
            U.checkout = saved

    def _run(self, argv, installed, main, release):
        import io, os, contextlib
        whl = 'pxrd_review-%s-py3-none-any.whl' % release
        info = {'installed': installed, 'main': main, 'release': release, 'release_url': U.RELEASES_URL,
                'wheel': 'https://example.invalid/' + whl, 'wheel_name': whl, 'sha256': 'ab' * 32, 'error': None}
        info['newest'] = max((main, release), key=U.vtuple); info['newer'] = U.newer(info['newest'], installed)
        calls = []
        saved = (U.check, U.checkout, U.subprocess.call, os.environ.pop('PXRD_LAUNCHER', None))
        try:
            U.check = lambda fetch=None: dict(info)
            U.checkout = lambda: None
            U.subprocess.call = lambda cmd, *a, **k: calls.append(cmd) or 0
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = U.main(argv)
        finally:
            U.check, U.checkout, U.subprocess.call = saved[:3]
            if saved[3] is not None:
                os.environ['PXRD_LAUNCHER'] = saved[3]
        return rc, out.getvalue(), calls

    def test_an_installed_copy_follows_the_release_not_main(self):
        # main already carries the next version, the latest release is the one installed: nothing to install, with or without --release
        for argv in ([], ['--release']):
            rc, out, calls = self._run(argv, '0.22.0', '0.23.0', '0.22.0')
            self.assertEqual((rc, calls), (0, []), argv)
            self.assertIn('the latest release (0.22.0) is not newer than this copy (0.22.0)', out)
            self.assertIn('The development branch is ahead, 0.23.0', out)
            self.assertNotIn('installing', out); self.assertNotIn('to use 0.23.0', out)
            rc, out, calls = self._run(argv + ['--check'], '0.22.0', '0.23.0', '0.22.0')
            self.assertEqual((rc, calls), (0, [])); self.assertNotIn('NEWER', out)

    def test_update_installs_the_release_wheel_by_its_hash(self):
        for argv in ([], ['--release']):
            rc, out, calls = self._run(argv, '0.21.0', '0.23.0', '0.22.0')
            self.assertEqual(rc, 0); self.assertEqual(len(calls), 1)
            self.assertTrue(calls[0][-1].startswith('https://example.invalid/pxrd_review-0.22.0-py3-none-any.whl#sha256='))
            self.assertIn('newer: 0.22.0 — installing', out); self.assertIn('to use 0.22.0.', out); self.assertNotIn('0.23.0 —', out)
            self.assertNotIn(U.MAIN_ZIP, ' '.join(calls[0]))
        rc, out, calls = self._run(['--check'], '0.21.0', '0.23.0', '0.22.0')
        self.assertEqual((rc, calls), (1, [])); self.assertIn('NEWER: 0.22.0', out)

    def test_main_only_when_asked_for_by_name(self):
        rc, out, calls = self._run(['--main'], '0.22.0', '0.23.0', '0.22.0')
        self.assertEqual(rc, 0); self.assertEqual(calls[0][-1], U.MAIN_ZIP); self.assertIn('to use 0.23.0.', out)
        rc, out, calls = self._run(['--main', '--check'], '0.22.0', '0.23.0', '0.22.0')
        self.assertEqual((rc, calls), (1, [])); self.assertIn('pxrd update --main', out)

    def test_a_release_without_a_wheel_installs_nothing(self):
        import io, contextlib
        info = {'installed': '0.21.0', 'main': '0.23.0', 'release': '0.22.0', 'release_url': U.RELEASES_URL, 'wheel': None, 'sha256': None,
                'newest': '0.22.0', 'newer': True, 'error': None}
        calls = []; saved = (U.check, U.checkout, U.subprocess.call)
        try:
            U.check = lambda fetch=None: dict(info); U.checkout = lambda: None
            U.subprocess.call = lambda cmd, *a, **k: calls.append(cmd) or 0
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = U.main([])
        finally:
            U.check, U.checkout, U.subprocess.call = saved
        self.assertEqual((rc, calls), (3, [])); self.assertIn('names no wheel', out.getvalue())

    def test_update_now_installs_the_release_wheel(self):
        # the window's button: the release's wheel with its hash — and with no wheel on the release, a failure that says so
        import types
        info = {'installed': '0.21.0', 'release': '0.22.0', 'wheel': 'https://example.invalid/w.whl', 'sha256': 'cd' * 32, 'newer': True}
        ran = []
        saved = (U.subprocess.run, U.subprocess.Popen, U.os._exit, U.time.sleep, U.checkout, U.os.name)
        wait = saved[3]
        try:
            U.checkout = lambda: None
            U.subprocess.run = lambda cmd, **kw: ran.append(cmd) or types.SimpleNamespace(returncode=1, stdout='', stderr='stopped here')
            U.subprocess.Popen = lambda *a, **k: ran.append(a[0])
            U.os._exit = lambda rc: None; U.time.sleep = lambda s: None
            for result, want in ((info, 'https://example.invalid/w.whl#sha256=' + 'cd' * 32), (dict(info, wheel=None), None)):
                ran.clear()
                with U._lock:
                    keep = U._state['result']; U._state['result'] = result
                with U._run_lock:
                    U._run.update(state='idle', log='', rc=None, how=None)
                try:
                    if U.os.name == 'nt':
                        self.skipTest('the Windows path hands pip to a helper window (packaging/smoke.py covers the build)')
                    U.gui_update([], {})
                    for _ in range(300):
                        st = U.run_status()
                        if st['state'] not in ('running', 'idle'):
                            break
                        wait(0.01)
                finally:
                    with U._lock:
                        U._state['result'] = keep
                self.assertEqual(st['state'], 'failed')
                if want:
                    self.assertEqual(ran[0][-1], want); self.assertNotIn(U.MAIN_ZIP, ' '.join(ran[0]))
                else:
                    self.assertEqual(ran, []); self.assertIn('no wheel', st['log'])
        finally:
            U.subprocess.run, U.subprocess.Popen, U.os._exit, U.time.sleep, U.checkout = saved[:5]
            with U._run_lock:
                U._run.update(state='idle', log='', rc=None, how=None)


if __name__ == '__main__':
    unittest.main()
