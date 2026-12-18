"""A packaged build puts a newer release in its own place (pxrd_review.selfupdate).

What is held here: nothing is installed without the SHA-256 the release publishes; the running copy is not touched until
the new one has passed its own test; the exchange of files either completes or is undone; and the finish step does
nothing for a copy that is not the one staged beside the folder it is told to replace. The real thing — a frozen build
replacing itself and reopening — is packaging/selfupdate_test.py, on the build machines.
"""
import hashlib, io, json, os, subprocess, sys, tempfile, time, unittest, zipfile
from unittest import mock

from pxrd_review import paths as P, selfupdate as S, update as U

PREFIX = 'https://github.com/%s/releases/download/' % U.REPO


def tree(root, files):
    for rel, text in files.items():
        p = os.path.join(root, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w') as f:
            f.write(text)


def listing(root):
    out = {}
    for d, _, names in os.walk(root):
        for n in names:
            p = os.path.join(d, n)
            with open(p) as f:
                out[os.path.relpath(p, root).replace(os.sep, '/')] = f.read()
    return out


class Where(unittest.TestCase):
    def test_the_copy_and_the_folder_it_is_replaced_in(self):
        j = lambda *parts: os.path.join(os.path.abspath(os.sep), *parts)                  # the same shapes under this system's separators
        self.assertEqual(S.layout(j('Applications', 'xl-eyes.app', 'Contents', 'MacOS', 'xl-eyes'), 'darwin'),
                         {'container': j('Applications'), 'exe': os.path.join('xl-eyes.app', 'Contents', 'MacOS', 'xl-eyes'), 'entry': 'xl-eyes.app'})
        self.assertEqual(S.layout(j('Users', 'a', 'Apps', 'xl-eyes 2.app', 'Contents', 'MacOS', 'xl-eyes'), 'darwin')['entry'], 'xl-eyes 2.app')   # renamed: it keeps its name
        self.assertIsNone(S.layout(j('usr', 'local', 'bin', 'xl-eyes'), 'darwin'))       # not an app bundle
        w = S.layout(j('p', 'xl-eyes', 'xl-eyes.exe'), 'win32')
        self.assertEqual((w['container'], w['exe'], w['entry']), (j('p', 'xl-eyes'), 'xl-eyes.exe', None))
        self.assertIsNone(S.layout(j('opt', 'xl-eyes', 'xl-eyes'), 'linux'))             # no build is made there

    def test_the_file_a_copy_updates_from(self):
        self.assertEqual(S.asset_suffix('win32'), '-windows-x64.zip')                    # also for an INSTALLED copy: its contents are replaced
        self.assertEqual(S.asset_suffix('darwin', 'arm64'), '-macos-arm64.dmg')
        self.assertEqual(S.asset_suffix('darwin', 'x86_64'), '-macos-x86_64.dmg')
        self.assertIsNone(S.asset_suffix('linux'))

    def test_a_copy_that_cannot_be_replaced_where_it_is_says_why(self):
        self.assertIn('not a packaged build', S.why_not())
        with tempfile.TemporaryDirectory() as box, mock.patch.object(P, 'frozen', return_value=True):
            lay = lambda c: mock.patch.object(S, 'layout', return_value={'container': c, 'exe': 'x', 'entry': None})
            with lay(box):
                self.assertEqual(S.why_not(), '')
                with mock.patch.object(S.shutil, 'disk_usage', return_value=mock.Mock(free=10)):
                    self.assertIn('free', S.why_not())
            with mock.patch.object(S, 'layout', return_value=None):
                self.assertIn('not laid out', S.why_not())
            with mock.patch.object(S.sys, 'platform', 'darwin'):
                with lay('/private/var/folders/xx/T/AppTranslocation/1234-AB/d'):
                    self.assertIn('Applications', S.why_not())                           # opened where it was downloaded
                with lay('/Volumes/xl-eyes 9.9.9'), mock.patch.object(S.os, 'access', return_value=False):
                    self.assertIn('disk image', S.why_not())
            with lay(box), mock.patch.object(S.os, 'access', return_value=False):
                self.assertIn('cannot be written', S.why_not())


class WhatARelaseOffers(unittest.TestCase):
    def release(self, tag='v9.0.0', pre=False, **over):
        v = tag.lstrip('v')
        names = ['pxrd_review-%s-py3-none-any.whl' % v, 'SHA256SUMS.txt', 'SHA256SUMS-packaged.txt', 'xl-eyes-%s-windows-x64.zip' % v,
                 'xl-eyes-%s-windows-x64-setup.exe' % v, 'xl-eyes-%s-macos-arm64.dmg' % v, 'xl-eyes-%s-macos-x86_64.dmg' % v]
        return dict({'tag_name': tag, 'prerelease': pre, 'html_url': 'https://github.com/x/releases/tag/' + tag,
                     'assets': [{'name': n, 'size': 1234, 'browser_download_url': PREFIX + '%s/%s' % (tag, n)} for n in names]}, **over)

    def fetch(self, latest, every=None):
        def f(url, timeout=None):
            if url == U.MAIN_INIT: return '__version__ = "0.0.1"\n'
            if url == U.RELEASE_API: return json.dumps(latest)
            if url == U.RELEASES_API: return json.dumps(every if every is not None else [latest])
            if url.endswith('/SHA256SUMS.txt'): return 'a' * 64 + '  pxrd_review-%s-py3-none-any.whl\n' % url.split('/')[-2].lstrip('v')
            if url.endswith('/SHA256SUMS-packaged.txt'):
                v = url.split('/')[-2].lstrip('v')
                return ''.join('%s  xl-eyes-%s%s\n' % (c * 64, v, s) for c, s in (('b', '-windows-x64.zip'), ('c', '-macos-arm64.dmg'), ('d', '-macos-x86_64.dmg')))
            raise OSError(url)
        return f

    def test_the_build_for_this_system_with_the_hash_published_for_it(self):
        rel = self.release()
        for plat, machine, name, sha in (('win32', 'AMD64', 'xl-eyes-9.0.0-windows-x64.zip', 'b' * 64), ('darwin', 'arm64', 'xl-eyes-9.0.0-macos-arm64.dmg', 'c' * 64),
                                         ('darwin', 'x86_64', 'xl-eyes-9.0.0-macos-x86_64.dmg', 'd' * 64)):
            with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(sys, 'platform', plat), mock.patch('platform.machine', return_value=machine), \
                    mock.patch.object(U, '_beside_exe', return_value=[]):
                r = U.check(self.fetch(rel))
            self.assertEqual((r['update_name'], r['update_sha256'], r['update_size']), (name, sha, 1234), plat)
            self.assertTrue(r['update'].startswith(PREFIX))
            self.assertEqual(r['sha256'], 'a' * 64)                                      # the wheel's own hash is still the wheel's
        self.assertIsNone(U.check(self.fetch(rel))['update'])                            # a pip install is offered no build

    def test_only_this_projects_download_of_this_release(self):
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(sys, 'platform', 'darwin'), mock.patch('platform.machine', return_value='arm64'):
            rel = self.release()
            for a in rel['assets']:
                a['browser_download_url'] = a['browser_download_url'].replace('https://github.com/', 'https://example.test/')
            self.assertIsNone(U.check(self.fetch(rel))['update'])                        # an address that is not the project's releases
            rel = self.release()
            for a in rel['assets']:
                a['name'] = a['name'].replace('xl-eyes-9.0.0-', 'xl-eyes-8.0.0-')
            self.assertIsNone(U.check(self.fetch(rel))['update'])                        # a build of another version attached to this release
            rel = self.release(); rel['assets'] = [a for a in rel['assets'] if a['name'] != 'SHA256SUMS-packaged.txt']
            r = U.check(self.fetch(rel))
            self.assertTrue(r['update']); self.assertIsNone(r['update_sha256'])          # no published hash: stage() refuses it

    def test_release_candidates_only_when_asked(self):
        final, rc = self.release('v9.0.0'), self.release('v9.1.0rc2', pre=True)
        every = [self.release('v9.1.0rc1', pre=True), rc, final, dict(self.release('v9.9.0'), draft=True)]
        f = self.fetch(final, every)
        self.assertEqual(U.check(f)['release'], '9.0.0')
        self.assertEqual(U.check(f, pre=True)['release'], '9.1.0rc2')                    # the highest published version; never a draft
        with mock.patch.dict(os.environ, {'PXRD_UPDATE_PRE': '1'}):
            self.assertEqual(U.check(f)['release'], '9.1.0rc2')
        self.assertEqual(U.check(self.fetch(final, [final]), pre=True)['release'], '9.0.0')
        self.assertEqual(U.check(self.fetch(final, [self.release('v9.1.0rc1', pre=True), self.release('v9.1.0')]), pre=True)['release'], '9.1.0')   # the release outranks its candidates


class TheQuestion(unittest.TestCase):
    def test_a_token_goes_to_the_api_and_nowhere_else(self):
        asked = []
        class Answer(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False
        def urlopen(req, timeout=None, context=None):
            asked.append((req.full_url, {k.lower(): v for k, v in req.header_items()}))
            return Answer(b'{}')
        with mock.patch.object(U.urllib.request, 'urlopen', urlopen):
            with mock.patch.dict(os.environ, {'PXRD_GITHUB_TOKEN': ' secret-token\n'}):
                for url in (U.RELEASE_API, U.RELEASES_API, U.MAIN_INIT, PREFIX + 'v9.0.0/SHA256SUMS.txt', 'https://api.github.com.evil.example/x'):
                    U._get(url)
                with tempfile.TemporaryDirectory() as d, self.assertRaises(S.UpdateError):       # (the hash is not this answer's: only the question is looked at)
                    S.download(PREFIX + 'v9.0.0/xl-eyes-9.0.0-macos-arm64.dmg', os.path.join(d, 'x.dmg'), 'a' * 64, opener=lambda req: urlopen(req))
            with_token = [u for u, h in asked if 'authorization' in h]
            self.assertEqual(with_token, [U.RELEASE_API, U.RELEASES_API])
            self.assertTrue(all(h['authorization'] == 'Bearer secret-token' for u, h in asked if 'authorization' in h))
            asked.clear()
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop('PXRD_GITHUB_TOKEN', None)
                U._get(U.RELEASE_API)
            self.assertNotIn('authorization', asked[0][1])                                       # none set, none sent


class Download(unittest.TestCase):
    def opener(self, data):
        return lambda req: io.BytesIO(data)

    def test_kept_only_with_the_published_hash(self):
        data = b'the build' * 1000; sha = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, 'x.zip'); said = []
            S.download(PREFIX + 'v1/x.zip', dest, sha.upper(), size=len(data), say=lambda m, replace=False: said.append(m), opener=self.opener(data))
            with open(dest, 'rb') as f:
                self.assertEqual(f.read(), data)
            os.remove(dest)
            with self.assertRaisesRegex(S.UpdateError, 'not the file the release published'):
                S.download(PREFIX + 'v1/x.zip', dest, 'e' * 64, opener=self.opener(data))
            self.assertFalse(os.path.exists(dest))                                       # a file that failed the check is not left lying
            for bad in (None, '', 'abc'):
                with self.assertRaisesRegex(S.UpdateError, 'no SHA-256'):
                    S.download(PREFIX + 'v1/x.zip', dest, bad, opener=self.opener(data))
            for url in ('https://example.test/x.zip', 'http://github.com/%s/releases/download/v1/x.zip' % U.REPO, 'file:///etc/passwd'):
                with self.assertRaisesRegex(S.UpdateError, 'not a download of this project'):
                    S.download(url, dest, sha, opener=self.opener(data))
            def breaks(req):
                raise OSError('the network went')
            with self.assertRaisesRegex(S.UpdateError, 'did not complete'):
                S.download(PREFIX + 'v1/x.zip', dest, sha, opener=breaks)
            with mock.patch.object(S, 'MAX_BYTES', 100), self.assertRaisesRegex(S.UpdateError, 'larger than any build'):
                S.download(PREFIX + 'v1/x.zip', dest, sha, opener=self.opener(data))
            self.assertEqual(os.listdir(d), [])


class Unpack(unittest.TestCase):
    def zip(self, path, files):
        with zipfile.ZipFile(path, 'w') as z:
            for name, text in files.items():
                z.writestr(name, text)

    def test_a_zip_holds_one_copy_and_nothing_outside_itself(self):
        with tempfile.TemporaryDirectory() as d:
            a = os.path.join(d, 'a.zip'); st = os.path.join(d, 'stage'); os.mkdir(st)
            self.zip(a, {'xl-eyes-9/xl-eyes.exe': 'new', 'xl-eyes-9/_internal/lib.dll': 'lib', 'xl-eyes-9/READ ME FIRST.txt': 'read'})
            src = S.unpack(a, st)
            self.assertEqual(src, os.path.join(os.path.realpath(st), 'xl-eyes-9'))
            self.assertEqual(listing(src), {'xl-eyes.exe': 'new', '_internal/lib.dll': 'lib', 'READ ME FIRST.txt': 'read'})
            for files, why in (({'../outside.txt': 'x', 't/xl-eyes.exe': 'x'}, 'outside itself'), ({'a/xl-eyes.exe': '1', 'b/xl-eyes.exe': '2'}, 'one copy'),
                               ({'a/readme.txt': '1'}, 'one copy')):
                st2 = tempfile.mkdtemp(dir=d); self.zip(a, files)
                with self.assertRaisesRegex(S.UpdateError, why):
                    S.unpack(a, st2)
            self.assertFalse(os.path.exists(os.path.join(d, 'outside.txt')))
            with self.assertRaisesRegex(S.UpdateError, 'not a build'):
                S.unpack(os.path.join(d, 'x.tar.gz'), st)


class Swap(unittest.TestCase):
    OLD = {'xl-eyes.exe': 'old exe', '_internal/a.dll': 'old a', '_internal/gone.dll': 'old only', 'READ ME.txt': 'installed read-me',
           'unins000.exe': 'uninstaller', 'unins000.dat': 'log'}
    NEW = {'xl-eyes.exe': 'new exe', '_internal/a.dll': 'new a', '_internal/b.dll': 'new b', 'READ ME FIRST.txt': 'the zip read-me'}
    PAIRS = [['_internal', '_internal'], ['xl-eyes.exe', 'xl-eyes.exe']]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.box = os.path.join(self.tmp.name, 'xl-eyes'); self.src = os.path.join(self.box, S.STAGE, 'xl-eyes-9')
        tree(self.box, self.OLD); tree(self.src, self.NEW)

    def beside(self):
        return {k: v for k, v in listing(self.box).items() if not k.startswith(S.STAGE)}

    def test_the_new_entries_take_the_old_ones_place(self):
        self.assertEqual(S.swap(self.box, self.src, self.PAIRS, 'xl-eyes.exe', '9.0.0', ask=lambda exe: '9.0.0'), '')
        # the build's entries are the new ones, whole (a library the new version no longer ships is gone); the folder's
        # other files — the installer's uninstaller, its read-me — are as they were, and the zip's read-me was not added
        self.assertEqual(self.beside(), {'xl-eyes.exe': 'new exe', '_internal/a.dll': 'new a', '_internal/b.dll': 'new b',
                                         'READ ME.txt': 'installed read-me', 'unins000.exe': 'uninstaller', 'unins000.dat': 'log'})
        self.assertFalse(os.path.exists(os.path.join(self.box, S.OLD)))

    def test_anything_wrong_and_the_old_copy_is_back(self):
        before = self.beside()
        def half(src, dst):                                  # the copy stops part-way: something of the new copy is on disk
            os.makedirs(dst) if os.path.isdir(src) else None
            raise OSError('disk full')
        real = os.rename
        def second_move_fails(a, b):                         # _internal is exchanged, then the exe cannot be moved in
            if os.path.basename(b) == 'xl-eyes.exe' and S.NEW in a:
                raise OSError('in use')
            return real(a, b)
        with mock.patch.object(S.os, 'rename', second_move_fails), mock.patch.object(S.os, 'name', 'posix'):
            err = S.swap(self.box, self.src, self.PAIRS, 'xl-eyes.exe', '9.0.0', ask=lambda exe: '9.0.0')
        self.assertIn('could not be exchanged', err); self.assertIn('the old copy was put back', err)
        self.assertEqual(self.beside(), before, 'half exchanged')
        for kw, why, said in (({'copy': half}, 'could not be exchanged', 'the old copy was not touched'), ({'ask': lambda exe: None}, 'answers nothing', 'the old copy was put back'),
                              ({'ask': lambda exe: '8.0.0'}, 'answers 8.0.0', 'the old copy was put back')):
            err = S.swap(self.box, self.src, self.PAIRS, 'xl-eyes.exe', '9.0.0', **dict({'ask': lambda exe: '9.0.0'}, **kw))
            self.assertIn(why, err); self.assertIn(said, err)
            self.assertEqual(self.beside(), before, why)
            self.assertFalse(os.path.exists(os.path.join(self.box, S.OLD))); self.assertFalse(os.path.exists(os.path.join(self.box, S.NEW)))
        # the slow part — the copying — is done before anything of the old copy is moved
        order = []
        def copying(src, dst):
            order.append(('copy', sorted(k for k in listing(self.box) if not k.startswith('.'))) ); S._copy(src, dst)
        self.assertEqual(S.swap(self.box, self.src, self.PAIRS, 'xl-eyes.exe', '9.0.0', ask=lambda exe: '9.0.0', copy=copying), '')
        self.assertTrue(order and all(seen == sorted(before) for _, seen in order), order)
        tree(self.box, self.OLD); S._clear(os.path.join(self.box, '_internal', 'b.dll'))    # back to the old copy for what follows
        # an entry the new copy does not have: seen BEFORE anything is moved
        err = S.swap(self.box, self.src, self.PAIRS + [['nowhere', 'nowhere']], 'xl-eyes.exe', '9.0.0', ask=lambda exe: '9.0.0')
        self.assertIn('missing nowhere', err); self.assertEqual(self.beside(), before)

    def test_a_renamed_app_keeps_its_name(self):
        box = os.path.join(self.tmp.name, 'Applications'); src = os.path.join(box, S.STAGE)
        tree(box, {'my eyes.app/Contents/MacOS/xl-eyes': 'old', 'Other.app/x': 'not ours'}); tree(src, {'xl-eyes.app/Contents/MacOS/xl-eyes': 'new'})
        asked = []
        err = S.swap(box, src, [['xl-eyes.app', 'my eyes.app']], 'my eyes.app/Contents/MacOS/xl-eyes', '9', ask=lambda exe: asked.append(exe) or '9', copy=lambda s, d: S.shutil.copytree(s, d))
        self.assertEqual(err, '')
        got = {k: v for k, v in listing(box).items() if not k.startswith(S.STAGE)}
        self.assertEqual(got, {'my eyes.app/Contents/MacOS/xl-eyes': 'new', 'Other.app/x': 'not ours'})
        self.assertEqual(asked, [os.path.join(box, 'my eyes.app/Contents/MacOS/xl-eyes')])


class Finish(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.box = os.path.join(self.tmp.name, 'xl-eyes'); self.src = os.path.join(self.box, S.STAGE, 'top')
        tree(self.box, {'xl-eyes.exe': 'old', '_internal/a': 'old'}); tree(self.src, {'xl-eyes.exe': 'new', '_internal/a': 'new'})
        self.cache = os.path.join(self.tmp.name, 'cache')
        p = mock.patch.object(P, 'cache_dir', return_value=self.cache); p.start(); self.addCleanup(p.stop)
        self.pairs = [['_internal', '_internal'], ['xl-eyes.exe', 'xl-eyes.exe']]

    def gone_pid(self):
        p = subprocess.Popen([sys.executable, '-c', 'pass']); p.wait()
        return p.pid

    def test_it_waits_for_the_tool_to_close_and_touches_nothing_while_it_is_open(self):
        with mock.patch.object(S, '_open_again') as again, mock.patch('builtins.print'):
            res = S.finish(self.box, self.src, self.pairs, 'xl-eyes.exe', os.getpid(), '9', was='8', relaunch=['x'], wait=0.3)
        self.assertFalse(res['ok']); self.assertIn('did not close', res['error'])
        self.assertEqual(listing(self.box)['xl-eyes.exe'], 'old')
        again.assert_not_called()                             # it is still open: nothing to open again
        self.assertEqual(S.last_result()['error'], res['error'])

    def test_done_it_says_so_and_opens_the_tool_again(self):
        relaunch = [os.path.join(self.box, 'xl-eyes.exe'), '-m', 'pxrd_review.gui.review_gui', 'folder', '--no-browser']
        with mock.patch.object(S, '_open_again') as again, mock.patch.object(S, 'ask_version', return_value='9'), mock.patch('builtins.print'):
            res = S.finish(self.box, self.src, self.pairs, 'xl-eyes.exe', self.gone_pid(), '9', was='8', relaunch=relaunch, cwd=self.tmp.name)
        self.assertTrue(res['ok'], res); self.assertEqual(listing(self.box)['xl-eyes.exe'], 'new')
        again.assert_called_once_with(relaunch, self.tmp.name, False)
        last = S.last_result()
        self.assertEqual((last['ok'], last['was'], last['to'], last['error']), (True, '8', '9', None))

    def test_an_application_is_reopened_as_one(self):
        # macOS opened the tool (the Finder, the Dock): it is reopened through macOS, with its arguments and its PXRD_
        # settings handed over by name — started directly it would answer the tab but have no Dock icon. The tab's
        # token does not go on that command line (every account of the machine can read one): it is left in a file
        # only the owner can open, which the reopened tool reads once and removes.
        app = os.path.join(self.tmp.name, 'Apps', 'xl-eyes.app'); exe = os.path.join(app, 'Contents', 'MacOS', 'xl-eyes')
        tree(self.tmp.name, {'Apps/xl-eyes.app/Contents/MacOS/xl-eyes': 'x'})
        home = os.path.join(self.tmp.name, 'a home'); handed = os.path.join(home, '.cache', S.HANDOVER)
        cmd = [exe, '-m', 'pxrd_review.gui.review_gui', '/a batch', '--port', '8123', '--no-browser']
        env = {'PXRD_GUI_TOKEN': 'tok', 'PXRD_GUI_PORT': '8123', 'PXRD_REVIEW_HOME': home, 'PXRD_GITHUB_TOKEN': 'gh-secret', 'HOME': '/Users/x', 'SECRET_OF_ANOTHER_PROGRAM': 's'}
        ran = []
        def run(line, **kw):
            ran.append(line); return mock.Mock(returncode=0)
        with mock.patch.object(S.sys, 'platform', 'darwin'), mock.patch.object(S.subprocess, 'run', side_effect=run), \
                mock.patch.object(S.subprocess, 'Popen', side_effect=AssertionError('started directly')), mock.patch.dict(os.environ, env, clear=True):
            S._open_again(cmd, self.tmp.name, as_app=True)
        self.assertEqual(ran, [['/usr/bin/open', '-n', '-g', app, '--env', 'PXRD_GUI_PORT=8123', '--env', 'PXRD_REVIEW_HOME=' + home,
                                '--args', '-m', 'pxrd_review.gui.review_gui', '/a batch', '--port', '8123', '--no-browser']])
        self.assertFalse(any('tok' in x or 'gh-secret' in x for x in ran[0]))
        with open(handed) as f:
            self.assertEqual(json.load(f), {'PXRD_GUI_TOKEN': 'tok'})                 # the tab's token — and never GitHub's
        if os.name != 'nt':
            self.assertEqual(os.stat(handed).st_mode & 0o777, 0o600)
        # … taken once by the reopened tool, then gone
        with mock.patch.dict(os.environ, {'PXRD_REVIEW_HOME': home}, clear=True):
            self.assertTrue(S.take_handover()); self.assertEqual(os.environ.get('PXRD_GUI_TOKEN'), 'tok')
            self.assertFalse(os.path.exists(handed)); self.assertFalse(S.take_handover())
        # not one that is old, not a link, not anything but the token, and never over a setting already made
        for make, want in ((lambda: (tree(home, {'.cache/' + S.HANDOVER: '{"PXRD_GUI_TOKEN": "old"}'}), os.utime(handed, (1, 1))), None),
                           (lambda: tree(home, {'.cache/' + S.HANDOVER: '{"PXRD_REVIEW_HOME": "/elsewhere", "PATH": "/x"}'}), None),
                           (lambda: tree(home, {'.cache/' + S.HANDOVER: 'not json'}), None)):
            make()
            with mock.patch.dict(os.environ, {'PXRD_REVIEW_HOME': home}, clear=True):
                S.take_handover()
                self.assertEqual((os.environ.get('PXRD_GUI_TOKEN'), os.environ.get('PATH'), os.environ.get('PXRD_REVIEW_HOME')), (want, None, home))
            self.assertFalse(os.path.lexists(handed))                             # whatever it was, it does not stay
        if os.name != 'nt':
            tree(home, {'elsewhere.json': '{"PXRD_GUI_TOKEN": "planted"}'}); os.symlink(os.path.join(home, 'elsewhere.json'), handed)
            with mock.patch.dict(os.environ, {'PXRD_REVIEW_HOME': home}, clear=True):
                self.assertFalse(S.take_handover()); self.assertNotIn('PXRD_GUI_TOKEN', os.environ)
            self.assertTrue(os.path.exists(os.path.join(home, 'elsewhere.json')))  # the link went, not what it pointed at
        tree(home, {'.cache/' + S.HANDOVER: '{"PXRD_GUI_TOKEN": "tok"}'})
        with mock.patch.dict(os.environ, {'PXRD_REVIEW_HOME': home, 'PXRD_GUI_TOKEN': 'set already'}, clear=True):
            S.take_handover(); self.assertEqual(os.environ['PXRD_GUI_TOKEN'], 'set already')
        # macOS will not (an older `open`, a refusal), or the token could not be left: started directly, as a tool typed in a terminal always is
        for refuses, as_app in ((mock.Mock(returncode=1), True), (OSError('no open'), True), (AssertionError('asked macOS'), False)):
            with mock.patch.object(S.sys, 'platform', 'darwin'), mock.patch.object(S.subprocess, 'run', side_effect=[refuses] if not isinstance(refuses, Exception) else refuses), \
                    mock.patch.object(S.subprocess, 'Popen') as direct, mock.patch.object(P, 'data_home', return_value=self.tmp.name), mock.patch.dict(os.environ, {'PXRD_REVIEW_HOME': home}):
                S._open_again(cmd, self.tmp.name, as_app=as_app)
            self.assertEqual(direct.call_args[0][0], cmd)
        with mock.patch.object(S.sys, 'platform', 'darwin'), mock.patch.object(S, '_hand_over', return_value=False), mock.patch.object(S.subprocess, 'run', side_effect=AssertionError('opened without its token')), \
                mock.patch.object(S.subprocess, 'Popen') as direct, mock.patch.object(P, 'data_home', return_value=self.tmp.name), mock.patch.dict(os.environ, env, clear=True):
            S._open_again(cmd, self.tmp.name, as_app=True)
        self.assertEqual(direct.call_args[0][0], cmd)
        with mock.patch.object(S.sys, 'platform', 'darwin'), mock.patch.object(S.os, 'getppid', return_value=1):
            self.assertTrue(S.finder_launched())
        with mock.patch.object(S.sys, 'platform', 'darwin'), mock.patch.object(S.os, 'getppid', return_value=4321):
            self.assertFalse(S.finder_launched())             # typed in a terminal: the terminal's
        with mock.patch.object(S.sys, 'platform', 'win32'), mock.patch.object(S.os, 'getppid', return_value=1):
            self.assertFalse(S.finder_launched())

    def test_failed_the_old_tool_is_opened_again_and_told_why(self):
        with mock.patch.object(S, '_open_again') as again, mock.patch.object(S, 'ask_version', return_value=None), mock.patch('builtins.print'):
            res = S.finish(self.box, self.src, self.pairs, 'xl-eyes.exe', self.gone_pid(), '9', relaunch=['x'])
        self.assertFalse(res['ok']); self.assertEqual(listing(self.box)['xl-eyes.exe'], 'old')
        again.assert_called_once()
        self.assertIn('put back', S.last_result()['error'])

    def test_another_process_of_this_copy_and_nothing_is_exchanged(self):
        with mock.patch.object(S, 'others', return_value=[4242]), mock.patch.object(S, '_open_again'), mock.patch('builtins.print'):
            res = S.finish(self.box, self.src, self.pairs, 'xl-eyes.exe', self.gone_pid(), '9', linger=0.3)
        self.assertIn('another xl-eyes process', res['error']); self.assertEqual(listing(self.box)['xl-eyes.exe'], 'old')
        # what the closed tool had started (a pdf worker inside one call) ends a moment after it: waited for, not refused
        seen = iter([[4242], [4242], [], []])
        with mock.patch.object(S, 'others', side_effect=lambda exe: next(seen, [])), mock.patch.object(S, '_open_again'), mock.patch.object(S, 'ask_version', return_value='9'), mock.patch('builtins.print'):
            res = S.finish(self.box, self.src, self.pairs, 'xl-eyes.exe', self.gone_pid(), '9', linger=10)
        self.assertTrue(res['ok'], res); self.assertEqual(listing(self.box)['xl-eyes.exe'], 'new')

    def test_opened_again_during_the_copy_and_nothing_is_moved(self):
        # the copying takes a while; a second click on the app in that time runs from the files about to be moved
        calls = []
        def others(exe):
            calls.append(exe); return [] if len(calls) == 1 else [777]             # nobody when asked first, somebody at the last look
        with mock.patch.object(S, 'others', side_effect=others), mock.patch.object(S, '_open_again'), mock.patch.object(S, 'ask_version', return_value='9'), mock.patch('builtins.print'):
            res = S.finish(self.box, self.src, self.pairs, 'xl-eyes.exe', self.gone_pid(), '9')
        self.assertIn('opened again from this folder meanwhile (process 777)', res['error']); self.assertIn('not touched', res['error'])
        self.assertEqual(listing(self.box)['xl-eyes.exe'], 'old'); self.assertEqual(listing(self.box)['_internal/a'], 'old')
        self.assertFalse(os.path.exists(os.path.join(self.box, S.NEW)))

    def test_a_number_given_to_another_process_does_not_hold_the_update(self):
        # Windows hands a process's number out again at once: "still running" may be somebody else. Nothing listening
        # where the tool listened says it has closed; something listening says it has not.
        import socket
        srv = socket.socket(); srv.bind(('127.0.0.1', 0)); srv.listen(1); port = str(srv.getsockname()[1])
        try:
            with mock.patch.dict(os.environ, {'PXRD_GUI_PORT': port}), mock.patch.object(S, '_open_again') as again, mock.patch('builtins.print'):
                res = S.finish(self.box, self.src, self.pairs, 'xl-eyes.exe', os.getpid(), '9', relaunch=['x'], wait=0.3)
            self.assertIn('did not close', res['error']); again.assert_not_called(); self.assertEqual(listing(self.box)['xl-eyes.exe'], 'old')
        finally:
            srv.close()
        with mock.patch.dict(os.environ, {'PXRD_GUI_PORT': port}), mock.patch.object(S, '_open_again') as again, mock.patch.object(S, 'ask_version', return_value='9'), mock.patch('builtins.print'):
            res = S.finish(self.box, self.src, self.pairs, 'xl-eyes.exe', os.getpid(), '9', relaunch=['x'], wait=0.3)
        self.assertTrue(res['ok'], res); again.assert_called_once(); self.assertEqual(listing(self.box)['xl-eyes.exe'], 'new')

    def args(self, **over):
        a = dict(container=self.box, src=self.src, pairs=json.dumps(self.pairs), exe='xl-eyes.exe', pid='1', version='9', was='8', relaunch=None, cwd=None)
        a.update(over)
        return mock.Mock(**a)

    def test_only_the_staged_copy_finishes_and_only_its_own_folder(self):
        with mock.patch.object(S, 'finish', return_value={'ok': True}) as fin, mock.patch('builtins.print'), mock.patch.object(S.sys, 'platform', 'win32'):
            self.assertEqual(S.finish_main(self.args()), 2)                       # not a packaged build
            with mock.patch.object(P, 'frozen', return_value=True):
                inside = os.path.join(self.src, 'xl-eyes.exe')
                with mock.patch.object(S.sys, 'executable', os.path.join(self.box, 'xl-eyes.exe')):
                    self.assertEqual(S.finish_main(self.args()), 2)               # the INSTALLED copy asked to finish: not the staged one
                with mock.patch.object(S.sys, 'executable', inside):
                    elsewhere = os.path.join(self.tmp.name, 'elsewhere'); tree(elsewhere, {'xl-eyes.exe': 'x'})
                    tree(self.box, {'Thesis/chapter.txt': 'not the tool', 'other.exe': 'another program'}); tree(self.src, {'Thesis/x': 'x'})
                    for bad in (dict(container=elsewhere), dict(src=elsewhere), dict(pairs='[["../x", "y"]]'), dict(pairs='[["a", "b/c"]]'), dict(pairs='[[".hidden", "x"]]'),
                                dict(pairs='[]'), dict(pairs='not json'), dict(exe='../xl-eyes.exe'), dict(exe=os.path.join(self.box, 'xl-eyes.exe')), dict(pid='0'),
                                dict(relaunch=json.dumps(['/bin/sh', '-c', 'x'])), dict(relaunch=json.dumps([inside])),
                                dict(pairs='[["xl-eyes.exe", "Thesis"]]'),                        # an entry of the build put over something else
                                dict(pairs='[["Thesis", "Thesis"]]'),                             # … or the build's own entries not among them
                                dict(pairs='[["_internal", "_internal"], ["xl-eyes.exe", "xl-eyes.exe"], ["nowhere", "nowhere"]]'),   # an entry the unpacked copy does not hold
                                dict(exe='other.exe')):                                           # its version asked of a program that is not one of the entries
                        self.assertEqual(S.finish_main(self.args(**bad)), 2, bad)
                    fin.assert_not_called()
                    ok = json.dumps([os.path.join(self.box, 'xl-eyes.exe'), '-m', 'pxrd_review.gui.review_gui'])
                    self.assertEqual(S.finish_main(self.args(relaunch=ok)), 0)
                    fin.assert_called_once()

    @unittest.skipIf(os.name == 'nt', 'links need a privilege on Windows')
    def test_a_link_where_the_stage_should_be_makes_no_copy_the_staged_one(self):
        # D/.xl-eyes-update -> the folder of the INSTALLED tool: with it, the installed copy "ran from the stage folder"
        # of D and was let loose on D's other entries
        installed = os.path.join(self.tmp.name, 'Installed'); d = os.path.join(self.tmp.name, 'D')
        tree(installed, {'xl-eyes.exe': 'the installed tool', '_internal/a': 'x'}); tree(d, {'xl-eyes.exe': 'x', '_internal/a': 'x', 'Thesis/chapter.txt': 'keep'})
        os.symlink(installed, os.path.join(d, S.STAGE))
        a = self.args(container=d, src=os.path.join(d, S.STAGE))
        with mock.patch.object(S, 'finish', return_value={'ok': True}) as fin, mock.patch('builtins.print'), mock.patch.object(S.sys, 'platform', 'win32'), \
                mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(S.sys, 'executable', os.path.join(installed, 'xl-eyes.exe')):
            self.assertEqual(S.finish_main(a), 2)
        fin.assert_not_called()

    def test_the_app_under_its_own_name_only(self):
        box = os.path.join(self.tmp.name, 'Applications'); src = os.path.join(box, S.STAGE); inside = os.path.join(src, 'xl-eyes.app', 'Contents', 'MacOS', 'xl-eyes')
        tree(box, {'My eyes.app/Contents/MacOS/xl-eyes': 'old', 'Other.app/x': 'another program'}); tree(src, {'xl-eyes.app/Contents/MacOS/xl-eyes': 'new'})
        a = lambda **over: self.args(**dict(dict(container=box, src=src, pairs='[["xl-eyes.app", "My eyes.app"]]', exe='My eyes.app/Contents/MacOS/xl-eyes'), **over))
        with mock.patch.object(S, 'finish', return_value={'ok': True}) as fin, mock.patch('builtins.print'), mock.patch.object(S.sys, 'platform', 'darwin'), \
                mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(S.sys, 'executable', inside):
            for bad in (dict(pairs='[["xl-eyes.app", "Documents"]]', exe='Documents/Contents/MacOS/xl-eyes'),       # the app put over a folder that is no app
                        dict(pairs='[["Other.app", "My eyes.app"]]'),                                              # something that is not the build's app
                        dict(pairs='[["xl-eyes.app", "My eyes.app"], ["xl-eyes.app", "Other.app"]]'),              # … and over a second app as well
                        dict(exe='Other.app/x')):
                self.assertEqual(S.finish_main(a(**bad)), 2, bad)
            fin.assert_not_called()
            self.assertEqual(S.finish_main(a()), 0); fin.assert_called_once()


class Stage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.box = os.path.join(self.tmp.name, 'xl-eyes'); tree(self.box, {'xl-eyes.exe': 'old', '_internal/a': 'old', 'READ ME FIRST.txt': 'old read-me'})
        self.zip = os.path.join(self.tmp.name, 'xl-eyes-9.0.0-windows-x64.zip')
        with zipfile.ZipFile(self.zip, 'w') as z:
            for n, t in {'xl-eyes-9.0.0/xl-eyes.exe': 'new', 'xl-eyes-9.0.0/_internal/a': 'new', 'xl-eyes-9.0.0/READ ME FIRST.txt': 'new read-me',
                         'xl-eyes-9.0.0/extra.txt': 'not beside the copy'}.items():
                z.writestr(n, t)
        self.sha = S.sha256_of(self.zip)
        for p in (mock.patch.object(S, 'why_not', return_value=''), mock.patch.object(S, 'others', return_value=[]),
                  mock.patch.object(S, 'layout', return_value={'container': self.box, 'exe': 'xl-eyes.exe', 'entry': None}),
                  mock.patch.object(P, 'cache_dir', return_value=os.path.join(self.tmp.name, 'cache'))):
            p.start(); self.addCleanup(p.stop)

    def test_tested_before_anything_is_touched(self):
        ran = []
        with mock.patch.object(S, 'self_test', side_effect=lambda exe: ran.append(exe) or (True, '')), mock.patch.object(S, 'ask_version', return_value='9.0.0'):
            st = S.stage(archive=self.zip, sha256=self.sha)
        self.assertEqual(ran, [st['new_exe']]); self.assertTrue(st['new_exe'].startswith(os.path.join(os.path.realpath(self.box), S.STAGE)))
        self.assertEqual((st['version'], st['container'], st['exe']), ('9.0.0', self.box, 'xl-eyes.exe'))
        # the exe, its _internal, and the zip's read-me BECAUSE this copy has one — never a file the folder does not hold
        self.assertEqual(st['pairs'], [['READ ME FIRST.txt'] * 2, ['_internal'] * 2, ['xl-eyes.exe'] * 2])
        self.assertEqual(listing(self.box)['xl-eyes.exe'], 'old')                # staging changed nothing of the running copy
        with open(os.path.join(self.box, S.STAGE, S.LOCK)) as f:
            self.assertEqual(f.read(), str(os.getpid()))
        self.assertTrue(S.stager_alive(os.path.join(self.box, S.STAGE)))         # in use, also for this process's own sweep
        with mock.patch.object(S.subprocess, 'Popen', return_value=mock.Mock(pid=os.getppid())) as started, mock.patch.object(S, '_MINE', set()):
            S.launch_finish(st, relaunch=[os.path.join(self.box, 'xl-eyes.exe'), 'gui'], env_extra={'PXRD_GUI_PORT': '8123'})
            with open(os.path.join(self.box, S.STAGE, S.LOCK)) as f:
                self.assertEqual(f.read(), str(os.getppid()))                     # handed on: marked with the finish step's process
        with mock.patch.object(S, '_MINE', set()):
            self.assertTrue(S.stager_alive(os.path.join(self.box, S.STAGE)))      # in use for as long as that process runs
        cmd, kw = started.call_args[0][0], started.call_args[1]
        self.assertEqual(cmd[:3], [st['new_exe'], 'update', '--finish'])
        self.assertEqual(cmd[cmd.index('--pid') + 1], str(os.getpid()))
        self.assertEqual(json.loads(cmd[cmd.index('--relaunch') + 1]), [os.path.join(self.box, 'xl-eyes.exe'), 'gui'])
        self.assertEqual((kw['env']['PXRD_GUI_PORT'], kw['env']['PYINSTALLER_RESET_ENVIRONMENT']), ('8123', '1'))
        self.assertFalse((os.path.realpath(kw['cwd']) + os.sep).startswith(os.path.realpath(self.box) + os.sep))   # never started from inside what is moved
        S._MINE.clear()

    def test_every_failure_leaves_the_copy_as_it_was_and_nothing_beside_it(self):
        before = listing(self.box)
        cases = [(dict(archive=self.zip, sha256='0' * 64), {}, 'does not have the SHA-256'), (dict(archive=self.zip, sha256=None), {}, 'does not have the SHA-256'),
                 (dict(archive=self.zip, sha256=self.sha), {'self_test': (False, 'python-docx: templates missing')}, 'did not pass its own test'),
                 (dict(archive=self.zip, sha256=self.sha), {'ask_version': None}, 'says it is nothing'),
                 (dict(info={'release': '9.0.0', 'update': None}), {}, 'no build for this system'),
                 (dict(info={'release': '9.0.0', 'update': PREFIX + 'v9.0.0/x.zip', 'update_name': 'x.zip', 'update_sha256': None}), {}, 'no SHA-256')]
        for kw, mocks, why in cases:
            with mock.patch.object(S, 'self_test', return_value=mocks.get('self_test', (True, ''))), mock.patch.object(S, 'ask_version', return_value=mocks.get('ask_version', '9.0.0')):
                with self.assertRaisesRegex(S.UpdateError, why):
                    S.stage(**kw)
            self.assertEqual(listing(self.box), before, why)
            self.assertFalse(os.path.exists(os.path.join(self.box, S.STAGE)), why)
        # the release says 9.1.0 and the download answers 9.0.0: not the release's build
        with open(self.zip, 'rb') as f:
            data = f.read()
        with mock.patch.object(S, 'self_test', return_value=(True, '')), mock.patch.object(S, 'ask_version', return_value='9.0.0'), \
                mock.patch.object(S.urllib.request, 'urlopen', side_effect=lambda *a, **k: io.BytesIO(data)):
            info = {'release': '9.1.0', 'update': PREFIX + 'v9.1.0/xl-eyes-9.1.0-windows-x64.zip', 'update_name': 'xl-eyes-9.1.0-windows-x64.zip', 'update_sha256': self.sha}
            with self.assertRaisesRegex(S.UpdateError, 'not 9.1.0'):
                S.stage(info)
            self.assertEqual(listing(self.box), before)
            st = S.stage(dict(info, release='9.0.0'))                             # … and the same download under its own version is taken
            self.assertEqual(st['version'], '9.0.0')
        self.assertEqual(os.listdir(os.path.join(self.tmp.name, 'cache')), [])    # the download itself is not kept

    def test_not_where_it_cannot_be_done_nor_beside_another_window_or_another_update(self):
        with mock.patch.object(S, 'why_not', return_value='this copy is running from the disk image'), self.assertRaisesRegex(S.UpdateError, 'disk image'):
            S.stage(archive=self.zip, sha256=self.sha)
        with mock.patch.object(S, 'others', return_value=[77]), self.assertRaisesRegex(S.UpdateError, 'another xl-eyes window'):
            S.stage(archive=self.zip, sha256=self.sha)
        tree(os.path.join(self.box, S.STAGE), {S.LOCK: str(os.getppid())})        # a live process is staging here
        with self.assertRaisesRegex(S.UpdateError, 'already being prepared'):
            S.stage(archive=self.zip, sha256=self.sha)
        self.assertTrue(os.path.exists(os.path.join(self.box, S.STAGE, S.LOCK)))


class Sweep(unittest.TestCase):
    def test_what_an_update_left_is_removed_at_the_next_start(self):
        self.assertIsNone(S.sweep())                                              # not a packaged build: nothing is looked at
        with tempfile.TemporaryDirectory() as box:
            tree(box, {'xl-eyes.exe': 'x', S.STAGE + '/top/xl-eyes.exe': 'staged', S.OLD + '/xl-eyes.exe': 'old', S.NEW + '/xl-eyes.exe': 'half', 'keep.txt': 'k'})
            with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(S, 'layout', return_value={'container': box, 'exe': 'xl-eyes.exe', 'entry': None}):
                S.sweep(delay=0.01).join(10)
                self.assertEqual(sorted(os.listdir(box)), ['keep.txt', 'xl-eyes.exe'])
                tree(box, {S.STAGE + '/' + S.LOCK: str(os.getppid()), S.OLD + '/x': 'old', S.NEW + '/x': 'being put in place'})
                S.sweep(delay=0.01, tries=1).join(10)
                # an update at work here is left alone, whole: its unpacked copy, the copy it is putting in place, and the
                # old one it keeps to go back to (taken from under it, a failed exchange had nothing to put back)
                self.assertEqual(sorted(os.listdir(box)), sorted([S.STAGE, S.NEW, S.OLD, 'keep.txt', 'xl-eyes.exe']))
                # … but a mark older than any update takes is left over: the number in it is somebody else's by now
                old = time.time() - S.LOCK_FRESH - 60; os.utime(os.path.join(box, S.STAGE, S.LOCK), (old, old))
                self.assertFalse(S.stager_alive(os.path.join(box, S.STAGE)))
                S.sweep(delay=0.01, tries=1).join(10)
                self.assertEqual(sorted(os.listdir(box)), ['keep.txt', 'xl-eyes.exe'])
                tree(box, {S.STAGE + '/' + S.LOCK: str(os.getpid())})             # … a stale mark of this very process is not one
                S.sweep(delay=0.01, tries=1).join(10)
                self.assertEqual(sorted(os.listdir(box)), ['keep.txt', 'xl-eyes.exe'])
                # … but the copy this process is preparing NOW is: the sweep starts seconds after the tool opens, and
                # an update begun in those seconds lost its unpacked copy to it
                tree(box, {S.STAGE + '/top/xl-eyes.exe': 'being staged'})
                with mock.patch.object(S, '_MINE', {os.path.realpath(os.path.join(box, S.STAGE))}):
                    S.sweep(delay=0.01, tries=1).join(10)
                    self.assertEqual(sorted(os.listdir(box)), [S.STAGE, 'keep.txt', 'xl-eyes.exe'])

    def test_a_link_is_unlinked_never_followed(self):
        if os.name == 'nt':
            self.skipTest('links need a privilege on Windows')
        with tempfile.TemporaryDirectory() as d:
            tree(d, {'precious/file.txt': 'keep'}); os.symlink(os.path.join(d, 'precious'), os.path.join(d, S.OLD))
            self.assertTrue(S._clear(os.path.join(d, S.OLD)))
            self.assertEqual(listing(d), {'precious/file.txt': 'keep'})


class Processes(unittest.TestCase):
    def test_alive(self):
        self.assertTrue(S.alive(os.getpid()))
        p = subprocess.Popen([sys.executable, '-c', 'pass']); p.wait()
        self.assertFalse(S.alive(p.pid))
        for bad in (0, -1, None, 'x'):
            self.assertFalse(S.alive(bad))

    @unittest.skipIf(os.name == 'nt', 'Windows keeps no ended process waiting for its parent')
    def test_a_tool_that_has_ended_has_closed_whether_or_not_its_parent_has_collected_it(self):
        p = subprocess.Popen([sys.executable, '-c', 'pass'])
        try:
            for _ in range(200):                             # ended, and not collected: this test has not waited for it
                state = subprocess.run(['ps', '-o', 'stat=', '-p', str(p.pid)], capture_output=True, text=True).stdout.strip()
                if state.startswith('Z'):
                    break
                time.sleep(0.02)
            self.assertTrue(state.startswith('Z'), state)
            os.kill(p.pid, 0)                                # it still answers the plain question …
            self.assertFalse(S.alive(p.pid))                 # … and is not running
            self.assertTrue(S._wait_gone(p.pid, 0.5))
        finally:
            p.wait()

    def test_another_window_is_a_process_of_this_copy_outside_this_family(self):
        exe = '/Applications/xl-eyes.app/Contents/MacOS/xl-eyes'; me = os.getpid()
        ps = '\n'.join(['    1     0 /sbin/launchd', '  500     1 /bin/zsh', '%5d   500 %s' % (me, exe), '  901 %5d %s' % (me, exe), '  902   901 %s' % exe,
                        '  700     1 %s' % exe, '  701   700 %s' % exe, '  800     1 /Applications/Other.app/Contents/MacOS/Other', 'garbage'])
        with mock.patch.object(S.sys, 'platform', 'darwin'), mock.patch.object(S.subprocess, 'run', return_value=mock.Mock(stdout=ps)), \
                mock.patch.object(S.os.path, 'realpath', side_effect=lambda p: p):
            self.assertEqual(S.others(exe), [700, 701])                           # not this process, its pdf workers (901, 902) or its shell
        with mock.patch.object(S.sys, 'platform', 'win32'):
            self.assertEqual(S.others(exe), [])                                   # Windows refuses the move instead: finish() puts the old copy back


class TheWindowAndTheCommand(unittest.TestCase):
    """Update now and `pxrd update` in a packaged build: the same answer, and never pip."""
    INFO = {'installed': '8.0.0', 'main': None, 'release': '9.0.0', 'newest': '9.0.0', 'newer': True, 'error': None, 'release_url': 'https://github.com/x/releases/tag/v9.0.0',
            'bundle': PREFIX + 'v9.0.0/xl-eyes-9.0.0-macos-arm64.dmg', 'update': PREFIX + 'v9.0.0/xl-eyes-9.0.0-macos-arm64.dmg', 'update_name': 'xl-eyes-9.0.0-macos-arm64.dmg',
            'update_sha256': 'c' * 64, 'wheel': None, 'sha256': None}
    ST = {'container': '/Applications', 'src': '/Applications/.xl-eyes-update', 'pairs': [['xl-eyes.app', 'xl-eyes.app']], 'exe': 'xl-eyes.app/Contents/MacOS/xl-eyes',
          'new_exe': '/Applications/.xl-eyes-update/xl-eyes.app/Contents/MacOS/xl-eyes', 'version': '9.0.0'}

    def setUp(self):
        saved = dict(U._run); self.addCleanup(lambda: U._run.update(saved))
        U._run.update(state='idle', log='', rc=None, how=None)
        keep = dict(U._state); self.addCleanup(lambda: U._state.update(keep))
        U._state.update(status='done', result=dict(self.INFO))
        for p in (mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(U.subprocess, 'run', side_effect=AssertionError('pip')),
                  mock.patch.object(U.subprocess, 'call', side_effect=AssertionError('pip')), mock.patch.object(U.subprocess, 'Popen', side_effect=AssertionError('a helper script'))):
            p.start(); self.addCleanup(p.stop)

    def wait(self):
        for _ in range(200):
            if U.run_status()['state'] != 'running':
                break
            time.sleep(0.02)
        return U.run_status()

    def test_update_now_stages_hands_over_and_closes(self):
        exits = []
        with mock.patch.object(S, 'stage', side_effect=lambda info, say=None: say('downloading: 3 MB of 40', replace=True) or say('downloading: 40 MB of 40', replace=True) or self.ST) as stage, \
                mock.patch.object(S, 'launch_finish') as fin, mock.patch.object(S, 'took_over', return_value=True) as took, \
                mock.patch.object(U.os, '_exit', side_effect=exits.append), mock.patch.object(U.time, 'sleep'):
            first = U.gui_update(['/a batch', '--port', '8123'], {'PXRD_GUI_TOKEN': 't', 'PXRD_GUI_PORT': '8123'})
            self.assertEqual(first['how'], 'download'); self.assertIn(first['state'], ('running', 'restarting'))
            for _ in range(200):
                if exits:
                    break
                time.sleep(0.02)
        r = U.run_status()
        self.assertEqual((r['state'], r['rc'], exits), ('restarting', 0, [0]))
        self.assertEqual(r['log'].count('downloading:'), 1); self.assertIn('40 MB of 40', r['log'])       # the count rewrites its own line
        stage.assert_called_once(); self.assertEqual(stage.call_args[0][0]['update_sha256'], 'c' * 64)
        (st,), kw = fin.call_args
        self.assertEqual(st, self.ST)
        self.assertEqual(kw['relaunch'], P.module_argv('pxrd_review.gui.review_gui') + ['/a batch', '--port', '8123', '--no-browser'])   # the same folder, port — and tab
        self.assertEqual(kw['env_extra'], {'PXRD_GUI_TOKEN': 't', 'PXRD_GUI_PORT': '8123'})
        took.assert_called_once_with(fin.return_value)

    def test_the_tool_does_not_close_unless_the_new_copy_took_over(self):
        # the finish step refused the job (it ended at once), or could not be started: closing now, nothing would come
        # back — the tool stays, says so, and the stage is given up so that the next Update now starts afresh
        for launch in (dict(return_value=mock.Mock(poll=lambda: 2)), dict(side_effect=OSError('cannot start'))):
            U._run.update(state='idle', log='', rc=None, how=None)
            with mock.patch.object(S, 'stage', return_value=self.ST), mock.patch.object(S, 'launch_finish', **launch), mock.patch.object(S, 'took_over', return_value=False), \
                    mock.patch.object(S, 'abandon') as abandon, mock.patch.object(U.os, '_exit', side_effect=AssertionError('closed')):
                U.gui_update(['folder'], {})
                r = self.wait()
            self.assertEqual((r['state'], r['how']), ('failed', 'download'), r); abandon.assert_called_once_with(self.ST)
        helper = mock.Mock(); helper.poll.side_effect = [None, None, 2]
        with mock.patch.object(S.time, 'sleep'):
            self.assertFalse(S.took_over(helper, seconds=5))                      # it ended while it was watched: it did not take over
        helper = mock.Mock(); helper.poll.return_value = None
        self.assertTrue(S.took_over(helper, seconds=0.3))                         # still there: it is waiting for this tool to close
        # a stage given up is nobody's: removed, and not 'being prepared' any more
        with tempfile.TemporaryDirectory() as box:
            sdir = os.path.join(box, S.STAGE); tree(sdir, {'top/xl-eyes.exe': 'x', S.LOCK: str(os.getpid())})
            with mock.patch.object(S, '_MINE', {os.path.realpath(sdir)}):
                self.assertTrue(S.stager_alive(sdir)); S.abandon({'container': box})
                self.assertFalse(os.path.exists(sdir)); self.assertFalse(S.stager_alive(sdir)); self.assertEqual(S._MINE, set())

    def test_a_failure_leaves_the_tool_running_and_says_why(self):
        for boom, why in ((S.UpdateError('the download is not the file the release published'), 'not the file the release published'),
                          (RuntimeError('unexpected'), 'could not be prepared (RuntimeError: unexpected)')):
            U._run.update(state='idle', log='', rc=None, how=None)
            with mock.patch.object(S, 'stage', side_effect=boom), mock.patch.object(S, 'launch_finish', side_effect=AssertionError('handed over')), \
                    mock.patch.object(U.os, '_exit', side_effect=AssertionError('closed')):
                U.gui_update(['folder'], {})
                r = self.wait()
            self.assertEqual((r['state'], r['how'], r['rc']), ('failed', 'download', 1)); self.assertIn(why, r['log'])

    def test_the_window_says_whether_it_can_and_how_the_last_one_ended(self):
        last = {'ok': False, 'error': 'the files could not be exchanged', 'when': 'then'}
        with mock.patch.object(S, 'why_not', return_value=''), mock.patch.object(S, 'last_result', return_value=last):
            st = U.status()
        self.assertEqual((st['frozen'], st['in_place'], st['why_not'], st['last'], st['checkout']), (True, True, '', last, None))
        self.assertNotIn('pip', st['pip'])
        with mock.patch.object(S, 'why_not', return_value='this copy is running from the disk image'), mock.patch.object(S, 'last_result', return_value=None):
            st = U.status()
        self.assertEqual((st['in_place'], st['why_not']), (False, 'this copy is running from the disk image'))
        with mock.patch.object(P, 'frozen', return_value=False):
            self.assertNotIn('frozen', U.status())                                # an ordinary install says nothing of it

    def run_main(self, argv, info=None, why='', stage=None, took=True):
        out = io.StringIO()
        with mock.patch.object(U, 'check', return_value=dict(self.INFO, **(info or {}))), mock.patch.object(S, 'why_not', return_value=why), \
                mock.patch.object(S, 'stage', side_effect=stage or (lambda *a, **k: self.ST)) as st, mock.patch.object(S, 'launch_finish') as fin, \
                mock.patch.object(S, 'took_over', return_value=took), mock.patch.object(S, 'abandon') as self.abandoned, \
                mock.patch.object(U, 'checkout', return_value=None), mock.patch('sys.stdout', out):
            rc = U.main(argv)
        return rc, out.getvalue(), st, fin

    def test_the_command(self):
        rc, out, st, fin = self.run_main([])
        self.assertEqual(rc, 0); st.assert_called_once(); fin.assert_called_once_with(self.ST); self.assertIn('takes this one\'s place', out)
        rc, out, st, fin = self.run_main(['--check'])
        self.assertEqual(rc, 1); self.assertIn('NEWER: 9.0.0', out); st.assert_not_called(); fin.assert_not_called()
        same = {'newer': False, 'newest': '8.0.0', 'release': '8.0.0'}
        for argv in ([], ['--check'], ['--check', '--force']):
            rc, out, st, fin = self.run_main(argv, same)
            self.assertEqual(rc, 0, argv); st.assert_not_called()                 # up to date, and --check installs nothing whatever else is said
        rc, out, st, fin = self.run_main(['--force'], same)
        self.assertEqual(rc, 0); st.assert_called_once(); fin.assert_called_once()   # the release put back over this copy
        rc, out, st, fin = self.run_main([], why='this copy is running from the disk image')
        self.assertEqual(rc, 3); self.assertIn('disk image', out); self.assertIn(self.INFO['bundle'], out); st.assert_not_called()
        def fails(*a, **k):
            raise S.UpdateError('the new copy did not pass its own test')
        rc, out, st, fin = self.run_main([], stage=fails)
        self.assertEqual(rc, 3); self.assertIn('NOT updated', out); self.assertIn(self.INFO['bundle'], out); fin.assert_not_called()
        # anything else that goes wrong is said the same way — a sentence and the download, never a traceback
        def breaks(*a, **k):
            raise PermissionError(13, 'Access is denied')
        rc, out, st, fin = self.run_main([], stage=breaks)
        self.assertEqual(rc, 3); self.assertIn('NOT updated: PermissionError', out); self.assertIn(self.INFO['bundle'], out)
        # and a finish step that would not take over: said, the stage given up
        rc, out, st, fin = self.run_main([], took=False)
        self.assertEqual(rc, 3); self.assertIn('would not take over', out); self.abandoned.assert_called_once_with(self.ST)

    def test_from_a_file_only_with_its_hash_and_only_a_packaged_build(self):
        rc, out, st, fin = self.run_main(['--from-file', 'x.dmg'])
        self.assertEqual(rc, 2); self.assertIn('--sha256', out); st.assert_not_called()
        rc, out, st, fin = self.run_main(['--from-file', 'x.dmg', '--sha256', 'f' * 64])
        self.assertEqual(rc, 0); self.assertEqual(st.call_args[1]['archive'], os.path.abspath('x.dmg')); self.assertEqual(st.call_args[1]['sha256'], 'f' * 64)
        fin.assert_called_once_with(self.ST)
        with mock.patch.object(P, 'frozen', return_value=False):
            rc, out, st, fin = self.run_main(['--from-file', 'x.dmg', '--sha256', 'f' * 64])
            self.assertEqual(rc, 2); self.assertIn('pip', out); st.assert_not_called()

    def test_pre_releases_are_asked_for_by_name(self):
        with mock.patch.object(U, 'check', return_value=dict(self.INFO, newer=False)) as chk, mock.patch('sys.stdout', io.StringIO()), mock.patch.object(S, 'why_not', return_value=''):
            U.main(['--check']); self.assertEqual(chk.call_args[1], {})           # the default: PXRD_UPDATE_PRE decides
            U.main(['--check', '--pre']); self.assertIs(chk.call_args[1]['pre'], True)


if __name__ == '__main__':
    unittest.main()
