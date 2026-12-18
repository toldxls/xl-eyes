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

    def test_one_checksum_file_for_the_wheel_and_the_builds(self):
        # a release from 0.24 on carries ONE checksum file, listing the wheel and the four builds: the hash of each is found in it
        rel = self.release(); rel['assets'] = [a for a in rel['assets'] if a['name'] != 'SHA256SUMS-packaged.txt']
        one = ('a' * 64 + '  pxrd_review-9.0.0-py3-none-any.whl\n'
               + ''.join('%s  xl-eyes-9.0.0%s\n' % (c * 64, s) for c, s in (('b', '-windows-x64.zip'), ('e', '-windows-x64-setup.exe'), ('c', '-macos-arm64.dmg'), ('d', '-macos-x86_64.dmg'))))
        asked = []
        def fetch(url, timeout=None):
            asked.append(url)
            if url == U.MAIN_INIT: return '__version__ = "0.0.1"\n'
            if url in (U.RELEASE_API, U.RELEASES_API): return json.dumps(rel if url == U.RELEASE_API else [rel])
            if url.endswith('/SHA256SUMS.txt'): return one
            raise OSError(url)
        for plat, machine, name, sha in (('win32', 'AMD64', 'xl-eyes-9.0.0-windows-x64.zip', 'b' * 64), ('darwin', 'arm64', 'xl-eyes-9.0.0-macos-arm64.dmg', 'c' * 64),
                                         ('darwin', 'x86_64', 'xl-eyes-9.0.0-macos-x86_64.dmg', 'd' * 64)):
            del asked[:]
            with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(sys, 'platform', plat), mock.patch('platform.machine', return_value=machine), \
                    mock.patch.object(U, '_beside_exe', return_value=[]):
                r = U.check(fetch)
            self.assertEqual((r['update_name'], r['update_sha256'], r['sha256']), (name, sha, 'a' * 64))
            self.assertEqual(len([u for u in asked if u.endswith('SHA256SUMS.txt')]), 1)          # read once for both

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
        has_open = mock.patch.object(S.os.path, 'exists', side_effect=lambda p, real=os.path.exists: True if p == '/usr/bin/open' else real(p))   # wherever this test runs
        has_open.start(); self.addCleanup(has_open.stop)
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


# ---------------------------------------------------------------------------------------------------------------------
# What a mutation run of this file's first version let through (119 of 285 single-line changes to the updater changed no
# test's outcome): the seam between the two copies, the lines only a failed put-back or a dead mark reach, that
# verification is on, and what stands behind ask_version / self_test / the disk image — each was a mock or nothing.

def script(path, body):
    """A stand-in for the tool's executable: a shell script (POSIX only)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write('#!/bin/sh\n' + body)
    os.chmod(path, 0o755)
    return path


class TheSeam(unittest.TestCase):
    """The OLD copy writes the finish step's command line and the NEW copy reads it: one round trip, through the real
    stage, launch_finish, argument parser and finish_main — every value must arrive, as itself."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.box = os.path.join(os.path.realpath(self.tmp.name), 'xl-eyes'); tree(self.box, {'xl-eyes.exe': 'old', '_internal/a': 'old'})
        self.zip = os.path.join(self.tmp.name, 'xl-eyes-9.0.0-windows-x64.zip')
        with zipfile.ZipFile(self.zip, 'w') as z:
            for n, t in {'xl-eyes-9.0.0/xl-eyes.exe': 'new', 'xl-eyes-9.0.0/_internal/a': 'new'}.items():
                z.writestr(n, t)
        for p in (mock.patch.object(S, 'why_not', return_value=''), mock.patch.object(S, 'others', return_value=[]),
                  mock.patch.object(S, 'layout', return_value={'container': self.box, 'exe': 'xl-eyes.exe', 'entry': None}),
                  mock.patch.object(P, 'cache_dir', return_value=os.path.join(self.tmp.name, 'cache')),
                  mock.patch.object(S, 'self_test', return_value=(True, '')), mock.patch.object(S, 'ask_version', return_value='9.0.0'),
                  mock.patch.object(U, 'installed', return_value='8.0.0')):
            p.start(); self.addCleanup(p.stop)
        self.addCleanup(S._MINE.clear)

    def round_trip(self, relaunch=None, cwd=None, finder=False, result=None):
        st = S.stage(archive=self.zip, sha256=S.sha256_of(self.zip))
        with mock.patch.object(S.subprocess, 'Popen', return_value=mock.Mock(pid=4321)) as started, mock.patch.object(S, 'finder_launched', return_value=finder):
            S.launch_finish(st, relaunch=relaunch, env_extra={'PXRD_GUI_PORT': '8123'}, cwd=cwd)
        cmd, kw = started.call_args[0][0], started.call_args[1]
        self.assertEqual(cmd[:3], [st['new_exe'], 'update', '--finish'])
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(S.sys, 'executable', st['new_exe']), mock.patch.object(S.sys, 'platform', 'win32'), \
                mock.patch.object(S, 'finish', return_value=result or {'ok': True}) as fin, mock.patch('builtins.print'):
            rc = U.main(cmd[2:])                              # as the new copy's launcher hands it on: everything after `update`
        return st, kw, fin, rc

    def test_every_value_arrives_as_itself(self):
        relaunch = [os.path.join(self.box, 'xl-eyes.exe'), '-m', 'pxrd_review.gui.review_gui', '/a batch', '--port', '8123', '--no-browser']
        st, kw, fin, rc = self.round_trip(relaunch=relaunch, cwd=self.tmp.name)
        self.assertEqual(rc, 0)
        fin.assert_called_once_with(self.box, st['src'], [['_internal', '_internal'], ['xl-eyes.exe', 'xl-eyes.exe']], 'xl-eyes.exe', os.getpid(), '9.0.0',
                                    was='8.0.0', relaunch=relaunch, cwd=self.tmp.name, as_app=False)
        self.assertEqual(st['src'], os.path.join(self.box, S.STAGE, 'xl-eyes-9.0.0'))         # the folder that HOLDS the entries, not the stage folder
        self.assertEqual(st['new_exe'], os.path.join(st['src'], 'xl-eyes.exe'))
        self.assertEqual(kw['cwd'], self.tmp.name)
        self.assertEqual((kw['stdin'], kw['close_fds']), (S.subprocess.DEVNULL, True))
        if os.name != 'nt':
            self.assertTrue(kw['start_new_session'])                                          # it must outlive the tool that started it
        self.assertEqual(os.path.basename(kw['stdout'].name), 'update.log')                    # what it prints is kept

    def test_never_started_from_inside_what_is_moved_and_reopened_as_it_was_opened(self):
        st, kw, fin, rc = self.round_trip(relaunch=[os.path.join(self.box, 'xl-eyes.exe')], cwd=os.path.join(self.box, '_internal'), finder=True)
        self.assertEqual(os.path.realpath(kw['cwd']), os.path.realpath(os.path.expanduser('~')))
        self.assertEqual(fin.call_args[1]['cwd'], kw['cwd']); self.assertIs(fin.call_args[1]['as_app'], True)   # macOS opened it: reopened through macOS
        S._MINE.clear(); S._clear(os.path.join(self.box, S.STAGE))
        st, kw, fin, rc = self.round_trip()                                                    # the command line: nothing to reopen
        self.assertIsNone(fin.call_args[1]['relaunch']); self.assertIs(fin.call_args[1]['as_app'], False)

    def test_a_finish_that_failed_says_so_by_its_exit(self):
        self.assertEqual(self.round_trip(result={'ok': False})[3], 1)
        # … and one that is not the finish step of an update prepared here never reaches finish at all
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(S, 'finish') as fin, mock.patch('builtins.print'), mock.patch('sys.stderr', io.StringIO()):
            self.assertEqual(U.main(['--finish', '--container', self.box, '--src', self.box, '--pairs', '[["a","a"]]', '--exe', 'a', '--pid', '1', '--version', '9']), 2)
        fin.assert_not_called()

    def test_the_last_result_is_cleared_before_a_new_attempt_and_written_before_the_tool_is_reopened(self):
        os.makedirs(P.cache_dir()); res = os.path.join(P.cache_dir(), S.RESULT)
        with open(res, 'w') as f:
            f.write('{"ok": false, "error": "an old failure"}')
        self.round_trip()
        self.assertFalse(os.path.exists(res))                                                  # the reopened tool must not read the try before this one
        self.assertIsNone(S.last_result())
        with open(res, 'w') as f:
            f.write('[1, 2]')
        self.assertIsNone(S.last_result())                                                     # something that is no record is no result
        order = []
        with mock.patch.object(S, '_write_result', side_effect=lambda r: order.append('written')), mock.patch.object(S, '_open_again', side_effect=lambda *a: order.append('reopened')), \
                mock.patch.object(S, 'swap', return_value=''), mock.patch.object(S, '_registry_version') as reg, mock.patch.object(S, 'alive', return_value=False), mock.patch('builtins.print'):
            S.finish(self.box, self.box, [], 'xl-eyes.exe', 1, '9', relaunch=['x'])
            self.assertEqual(order, ['written', 'reopened']); reg.assert_called_once_with(self.box, '9')
        with mock.patch.object(S, '_write_result'), mock.patch.object(S, '_open_again'), mock.patch.object(S, 'swap', return_value='it failed'), \
                mock.patch.object(S, '_registry_version') as reg, mock.patch.object(S, 'alive', return_value=False), mock.patch('builtins.print'):
            S.finish(self.box, self.box, [], 'xl-eyes.exe', 1, '9')
            reg.assert_not_called()                                                            # Windows' list of apps is told only of an update that happened


class SafetyLines(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.box = os.path.join(self.tmp.name, 'xl-eyes'); self.src = os.path.join(self.box, S.STAGE, 'top')
        tree(self.box, {'xl-eyes.exe': 'old', '_internal/a': 'old'}); tree(self.src, {'xl-eyes.exe': 'new', '_internal/a': 'new'})
        self.pairs = [['_internal', '_internal'], ['xl-eyes.exe', 'xl-eyes.exe']]
        self.addCleanup(S._MINE.clear)

    def test_an_old_copy_that_cannot_be_put_back_is_kept_and_said_to_be(self):
        real = os.rename
        def rename(a, b):
            if S.OLD in a:                                    # the put-back itself fails
                raise OSError('in use')
            return real(a, b)
        with mock.patch.object(S.os, 'rename', rename), mock.patch.object(S.os, 'name', 'posix'):
            err = S.swap(self.box, self.src, self.pairs, 'xl-eyes.exe', '9', ask=lambda exe: None)
        self.assertIn('could not be put back', err); self.assertIn(os.path.join(self.box, S.OLD), err); self.assertNotIn('was put back', err)
        self.assertEqual(listing(os.path.join(self.box, S.OLD)), {'xl-eyes.exe': 'old', '_internal/a': 'old'})   # the only copy of the old tool: not deleted

    def test_what_an_earlier_update_left_and_cannot_be_removed_stops_the_next(self):
        tree(self.box, {S.OLD + '/x': 'left'})
        with mock.patch.object(S, '_clear', return_value=False):
            err = S.swap(self.box, self.src, self.pairs, 'xl-eyes.exe', '9', ask=lambda exe: '9')
        self.assertIn('could not be removed', err); self.assertEqual(listing(self.box)['xl-eyes.exe'], 'old')
        with mock.patch.object(S, 'why_not', return_value=''), mock.patch.object(S, 'others', return_value=[]), \
                mock.patch.object(S, 'layout', return_value={'container': self.box, 'exe': 'xl-eyes.exe', 'entry': None}), mock.patch.object(S, '_clear', return_value=False):
            with self.assertRaisesRegex(S.UpdateError, 'could not be removed'):
                S.stage(archive='x.zip', sha256='0' * 64)

    def test_an_entry_the_folder_did_not_hold_yet_is_simply_put_in(self):
        tree(self.src, {'READ ME FIRST.txt': 'new read-me'})
        self.assertEqual(S.swap(self.box, self.src, self.pairs + [['READ ME FIRST.txt'] * 2], 'xl-eyes.exe', '9', ask=lambda exe: '9'), '')
        self.assertEqual(listing(self.box)['READ ME FIRST.txt'], 'new read-me')
        self.assertFalse(os.path.exists(os.path.join(self.box, S.NEW))); self.assertFalse(os.path.exists(os.path.join(self.box, S.OLD)))

    def test_a_file_from_disk_is_compared_with_its_hash_before_it_is_opened(self):
        bad = os.path.join(self.tmp.name, 'x.zip')
        with open(bad, 'wb') as f:
            f.write(b'not the build')
        with mock.patch.object(S, 'why_not', return_value=''), mock.patch.object(S, 'others', return_value=[]), \
                mock.patch.object(S, 'layout', return_value={'container': self.box, 'exe': 'xl-eyes.exe', 'entry': None}), \
                mock.patch.object(S, 'unpack', side_effect=AssertionError('opened before its hash was compared')):
            with self.assertRaisesRegex(S.UpdateError, 'does not have the SHA-256'):
                S.stage(archive=bad, sha256='1' * 64)

    def test_a_download_that_is_no_archive_leaves_nothing_and_holds_nothing(self):
        bad = os.path.join(self.tmp.name, 'x.zip')
        with open(bad, 'wb') as f:
            f.write(b'not a zip at all')
        with mock.patch.object(S, 'why_not', return_value=''), mock.patch.object(S, 'others', return_value=[]), \
                mock.patch.object(S, 'layout', return_value={'container': self.box, 'exe': 'xl-eyes.exe', 'entry': None}):
            for _ in (1, 2):                                  # twice: the first failure must not leave the folder claimed
                with self.assertRaisesRegex(S.UpdateError, 'could not be prepared here'):
                    S.stage(archive=bad, sha256=S.sha256_of(bad))
                self.assertEqual(S._MINE, set())
                self.assertFalse(os.path.exists(os.path.join(self.box, S.STAGE)))             # … nor anything of it on disk
        self.assertEqual(listing(self.box)['xl-eyes.exe'], 'old')

    def test_a_mark_of_a_process_that_has_ended_holds_nothing(self):
        p = subprocess.Popen([sys.executable, '-c', 'pass']); p.wait()
        sdir = os.path.join(self.box, S.STAGE); tree(sdir, {S.LOCK: str(p.pid)})
        self.assertFalse(S.stager_alive(sdir))
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(S, 'layout', return_value={'container': self.box, 'exe': 'xl-eyes.exe', 'entry': None}):
            S.sweep(delay=0.01, tries=1).join(10)
        self.assertFalse(os.path.exists(sdir))

    def test_a_download_cut_short_is_not_left_on_disk(self):
        class Cut(io.BytesIO):
            def read(self, n=-1):
                if self.tell() > 0:
                    raise OSError('connection reset')
                return super().read(n)
        dest = os.path.join(self.tmp.name, 'x.zip')
        with self.assertRaisesRegex(S.UpdateError, 'did not complete'):
            S.download(PREFIX + 'v1/x.zip', dest, 'a' * 64, opener=lambda req: Cut(b'x' * 200000))
        self.assertFalse(os.path.exists(dest))

    def test_the_tool_is_waited_for(self):
        p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(1.2)'])
        try:
            t0 = time.monotonic()
            with mock.patch.object(S, 'ask_version', return_value='9'), mock.patch.object(S, 'others', return_value=[]), mock.patch('builtins.print'), \
                    mock.patch.object(P, 'cache_dir', return_value=os.path.join(self.tmp.name, 'cache')):
                import threading
                threading.Thread(target=p.wait, daemon=True).start()          # its parent collects it, as a shell or the Finder does
                res = S.finish(self.box, self.src, self.pairs, 'xl-eyes.exe', p.pid, '9')
            self.assertTrue(res['ok'], res); self.assertGreater(time.monotonic() - t0, 0.9)   # it waited for the tool, and then went on
            self.assertEqual(listing(self.box)['xl-eyes.exe'], 'new')
        finally:
            p.wait()
        import inspect
        self.assertGreaterEqual(inspect.signature(S.finish).parameters['wait'].default, 60)   # a tool with a long rerun in hand is given time to close


class Trust(unittest.TestCase):
    def test_verification_is_never_off(self):
        import ssl
        ctx = U._ssl_context()
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED); self.assertTrue(ctx.check_hostname)
        seen = []
        class Answer(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False
        def urlopen(req, timeout=None, context=None):
            seen.append(context); return Answer(b'{}')
        with mock.patch.object(U.urllib.request, 'urlopen', urlopen), tempfile.TemporaryDirectory() as d:
            U._get(U.RELEASE_API)
            with self.assertRaises(S.UpdateError):            # (not this answer's hash: only how it was asked is looked at)
                S.download(PREFIX + 'v9/x.dmg', os.path.join(d, 'x'), 'a' * 64)
        self.assertEqual(len(seen), 2)
        for ctx in seen:                                      # the release record AND the build: asked with a verifying context, by name
            self.assertIsNotNone(ctx); self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED); self.assertTrue(ctx.check_hostname)

    def test_the_projects_address_at_the_start_and_nowhere_else(self):
        with tempfile.TemporaryDirectory() as d:
            for url in ('https://example.test/?' + PREFIX + 'v1/x.zip', 'https://example.test/' + PREFIX, PREFIX.replace('https://', 'https://evil.example@')):
                with self.assertRaisesRegex(S.UpdateError, 'not a download of this project'):
                    S.download(url, os.path.join(d, 'x'), 'a' * 64, opener=lambda req: io.BytesIO(b''))

    def release(self, sums_packaged, sums='', extra=()):
        names = ['pxrd_review-9.0.0-py3-none-any.whl', 'SHA256SUMS.txt', 'SHA256SUMS-packaged.txt', 'xl-eyes-9.0.0-windows-x64.zip', 'xl-eyes-9.0.0-windows-x64-setup.exe',
                 'xl-eyes-9.0.0-macos-arm64.dmg'] + list(extra)
        rel = {'tag_name': 'v9.0.0', 'html_url': 'x', 'assets': [{'name': n, 'browser_download_url': PREFIX + 'v9.0.0/' + n} for n in names]}
        def fetch(url, timeout=None):
            if url == U.RELEASE_API: return json.dumps(rel)
            if url.endswith('/SHA256SUMS.txt'): return sums or ('a' * 64 + '  pxrd_review-9.0.0-py3-none-any.whl\n')
            if url.endswith('/SHA256SUMS-packaged.txt'): return sums_packaged
            raise OSError(url)
        return fetch

    def check(self, fetch, platform='darwin', beside=()):
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(sys, 'platform', platform), mock.patch('platform.machine', return_value='arm64'), \
                mock.patch.object(U, '_beside_exe', return_value=list(beside)):
            return U.check(fetch)

    def test_the_hash_is_the_one_published_for_exactly_this_file(self):
        dmg = 'xl-eyes-9.0.0-macos-arm64.dmg'
        self.assertEqual(self.check(self.release('c' * 64 + '  ' + dmg + '\n'))['update_sha256'], 'c' * 64)
        for line in ('c' * 64 + '  ' + dmg + '.sig\n', 'c' * 64 + '  old-' + dmg + '\n', 'c' * 63 + '  ' + dmg + '\n', '# ' + 'c' * 64 + '  ' + dmg + '\n'):
            self.assertIsNone(self.check(self.release(line))['update_sha256'], line)             # a line for another file, a short hash, a comment
        # the wheel's hash never stands in for the build's, nor the build's for the wheel's
        r = self.check(self.release('', sums='a' * 64 + '  pxrd_review-9.0.0-py3-none-any.whl\n'))
        self.assertEqual((r['sha256'], r['update_sha256']), ('a' * 64, None))
        r = self.check(self.release('c' * 64 + '  ' + dmg + '\n', sums='b' * 64 + '  something-else.whl\n'))
        self.assertEqual((r['sha256'], r['update_sha256']), (None, 'c' * 64))

    def test_an_installed_windows_copy_updates_from_the_zip_though_its_download_is_the_installer(self):
        fetch = self.release('b' * 64 + '  xl-eyes-9.0.0-windows-x64.zip\n' + 'e' * 64 + '  xl-eyes-9.0.0-windows-x64-setup.exe\n')
        r = self.check(fetch, platform='win32', beside=['xl-eyes.exe', '_internal', 'unins000.exe'])
        self.assertTrue(r['bundle'].endswith('-setup.exe'))                                    # what the page links for a download by hand
        self.assertEqual((r['update_name'], r['update_sha256']), ('xl-eyes-9.0.0-windows-x64.zip', 'b' * 64))   # what the copy replaces its own files from
        r = self.check(fetch, platform='win32', beside=['xl-eyes.exe', '_internal', 'UNINS000.EXE'])
        self.assertTrue(r['bundle'].endswith('-setup.exe'))                                    # the uninstaller, however Windows spells it

    def test_an_archive_names_nothing_beside_its_own_folder(self):
        with tempfile.TemporaryDirectory() as d:
            st = os.path.join(d, 'stage'); os.mkdir(st); a = os.path.join(d, 'a.zip')
            with zipfile.ZipFile(a, 'w') as z:                # 'stage-other' begins with 'stage': a sibling, not inside
                z.writestr('../stage-other/x.txt', 'x'); z.writestr('t/xl-eyes.exe', 'x')
            with self.assertRaisesRegex(S.UpdateError, 'outside itself'):
                S.unpack(a, st)
            self.assertFalse(os.path.exists(os.path.join(d, 'stage-other')))


@unittest.skipIf(os.name == 'nt', 'the stand-ins are shell scripts')
class WhatTheNewCopyIsAsked(unittest.TestCase):
    """ask_version and self_test for real, against a script standing in for the tool."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.exe = os.path.join(self.tmp.name, 'tool')

    def test_its_version_is_what_ITS_manifest_says(self):
        script(self.exe, 'echo "$@" > "$0.asked"; [ "$1" = manifest ] && echo \'{"version": "9.0.0", "frozen": true}\'\n')
        self.assertEqual(S.ask_version(self.exe), '9.0.0')
        with open(self.exe + '.asked') as f:
            self.assertEqual(f.read().strip(), 'manifest')
        script(self.exe, 'echo \'{"version": "9.0.0"}\'; exit 3\n'); self.assertIsNone(S.ask_version(self.exe))     # it failed: what it printed is no answer
        script(self.exe, 'echo not json\n'); self.assertIsNone(S.ask_version(self.exe))
        self.assertIsNone(S.ask_version(os.path.join(self.tmp.name, 'no such tool')))

    def test_its_selftest_must_pass_in_a_state_folder_of_its_own_as_a_copy_of_its_own(self):
        script(self.exe, 'echo "$1 home=$PXRD_REVIEW_HOME reset=$PYINSTALLER_RESET_ENVIRONMENT pyi=[$_PYI_APPLICATION_HOME_DIR$_MEIPASS2] check=$PXRD_NO_UPDATE_CHECK cwd=$(pwd)"\n')
        with mock.patch.dict(os.environ, {'_PYI_APPLICATION_HOME_DIR': '/the/running/copy', '_MEIPASS2': '/the/running/copy', 'PXRD_REVIEW_HOME': '/the/reviewers/own'}):
            ok, said = S.self_test(self.exe)
        self.assertTrue(ok)
        self.assertIn('selftest home=', said); self.assertNotIn('/the/reviewers/own', said)     # not in the reviewer's state folder
        self.assertIn('reset=1', said); self.assertIn('pyi=[]', said); self.assertIn('check=1', said)   # … nor as a child of the running copy
        home = said.split('home=')[1].split(' ')[0]
        self.assertFalse(os.path.exists(home))                                                 # the folder it ran in is gone
        script(self.exe, 'echo "python-docx: templates missing"; exit 1\n')
        self.assertEqual(S.self_test(self.exe), (False, 'python-docx: templates missing\n'))
        self.assertFalse(S.self_test(os.path.join(self.tmp.name, 'no such tool'))[0])           # a copy that cannot start did not pass

    def test_stage_asks_the_staged_copy_and_finish_looks_for_windows_of_the_installed_one(self):
        box = os.path.join(self.tmp.name, 'xl-eyes'); tree(box, {'xl-eyes.exe': 'old', '_internal/a': 'old'})
        z = os.path.join(self.tmp.name, 'b.zip')
        with zipfile.ZipFile(z, 'w') as f:
            f.writestr('top/xl-eyes.exe', 'new'); f.writestr('top/_internal/a', 'new')
        asked = []
        with mock.patch.object(S, 'why_not', return_value=''), mock.patch.object(S, 'others', return_value=[]), mock.patch.object(P, 'cache_dir', return_value=os.path.join(self.tmp.name, 'c')), \
                mock.patch.object(S, 'layout', return_value={'container': box, 'exe': 'xl-eyes.exe', 'entry': None}), \
                mock.patch.object(S, 'self_test', side_effect=lambda exe: asked.append(('selftest', exe)) or (True, '')), \
                mock.patch.object(S, 'ask_version', side_effect=lambda exe: asked.append(('version', exe)) or '9'):
            st = S.stage(archive=z, sha256=S.sha256_of(z))
        self.assertEqual(asked, [('selftest', st['new_exe']), ('version', st['new_exe'])]); self.assertNotEqual(st['new_exe'], os.path.join(box, 'xl-eyes.exe'))
        S._MINE.clear()
        looked = []
        with mock.patch.object(S, 'others', side_effect=lambda exe: looked.append(exe) or []), mock.patch.object(S, 'swap', return_value=''), mock.patch.object(S, 'alive', return_value=False), \
                mock.patch.object(S, '_write_result'), mock.patch('builtins.print'):
            S.finish(box, st['src'], st['pairs'], 'xl-eyes.exe', 1, '9')
        self.assertEqual(looked, [os.path.join(box, 'xl-eyes.exe')])                           # the copy being replaced — not the one doing the replacing

    def test_the_reopened_tool_is_a_copy_of_its_own_too(self):
        with mock.patch.object(S.subprocess, 'Popen') as started, mock.patch.object(P, 'data_home', return_value=self.tmp.name), \
                mock.patch.dict(os.environ, {'_PYI_APPLICATION_HOME_DIR': '/the/finish/steps/copy', 'PXRD_GUI_PORT': '8123'}):
            S._open_again([self.exe, 'gui'], os.path.join(self.tmp.name, 'a folder that is gone'))
        kw = started.call_args[1]
        self.assertNotIn('_PYI_APPLICATION_HOME_DIR', kw['env']); self.assertEqual(kw['env']['PYINSTALLER_RESET_ENVIRONMENT'], '1'); self.assertEqual(kw['env']['PXRD_GUI_PORT'], '8123')
        self.assertEqual(os.path.realpath(kw['cwd']), os.path.realpath(os.path.expanduser('~')))    # its folder went: the home folder
        self.assertTrue(kw['start_new_session'])
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, 'pxrd.log')))               # what it prints is kept, as for a tool the Finder opened


@unittest.skipIf(os.name == 'nt', 'a disk image is macOS\'s; the stand-in commands are POSIX')
class TheDiskImage(unittest.TestCase):
    """unpack() for a .dmg, with the two macOS commands replaced by ones that copy a folder: every line of it runs."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.image = os.path.join(self.tmp.name, 'image'); tree(self.image, {'xl-eyes.app/Contents/MacOS/xl-eyes': 'new', 'READ ME FIRST.txt': 'r'})
        self.log = os.path.join(self.tmp.name, 'log'); self.dmg = os.path.join(self.tmp.name, 'xl-eyes-9-macos-arm64.dmg')
        with open(self.dmg, 'w') as f:
            f.write('a disk image')
        note = lambda what: '/bin/sh', '-c'
        self.attach = lambda a, m: ['/bin/sh', '-c', 'echo "attach $0" >> "%s"; cp -R "%s"/. "$0"/' % (self.log, self.image), m]
        self.detach = lambda a, m: ['/bin/sh', '-c', 'echo "detach $0" >> "%s"; rm -rf "$0"/* ' % self.log, m]
        self.fails = lambda a, m: ['/bin/sh', '-c', 'echo "refused $0" >> "%s"; exit 1' % self.log, m]
        self.stage = os.path.join(self.tmp.name, 'stage'); os.mkdir(self.stage)
        self.copy = mock.patch.object(S, '_copy', side_effect=lambda s, d: S.shutil.copytree(s, d, symlinks=True)); self.copy.start(); self.addCleanup(self.copy.stop)

    def said(self):
        with open(self.log) as f:
            return [ln.split()[0] for ln in f.read().splitlines()]

    def test_the_app_is_copied_out_and_the_image_let_go(self):
        with mock.patch.object(S, 'ATTACH', (self.attach,)), mock.patch.object(S, 'DETACH', (self.detach,)):
            src = S.unpack(self.dmg, self.stage)
        self.assertEqual(src, self.stage); self.assertEqual(listing(self.stage), {'xl-eyes.app/Contents/MacOS/xl-eyes': 'new'})   # the app, under its own name, and nothing else
        self.assertEqual(self.said(), ['attach', 'detach'])

    def test_the_second_way_is_tried_when_the_first_is_gone(self):
        with mock.patch.object(S, 'ATTACH', (self.fails, self.attach)), mock.patch.object(S, 'DETACH', (lambda a, m: ['/no/such/tool'], self.detach)):
            S.unpack(self.dmg, self.stage)
        self.assertEqual(self.said(), ['refused', 'attach', 'detach']); self.assertIn('xl-eyes.app/Contents/MacOS/xl-eyes', listing(self.stage))
        with mock.patch.object(S, 'ATTACH', (self.fails, self.fails)), mock.patch.object(S, 'DETACH', (self.detach,)), self.assertRaisesRegex(S.UpdateError, 'could not be opened'):
            S.unpack(self.dmg, os.path.join(self.tmp.name, 'stage2'))

    def test_an_app_that_is_a_link_out_of_the_image_is_not_taken_and_the_image_is_let_go_all_the_same(self):
        elsewhere = os.path.join(self.tmp.name, 'elsewhere.app'); tree(elsewhere, {'Contents/MacOS/xl-eyes': 'planted'})
        S.shutil.rmtree(os.path.join(self.image, 'xl-eyes.app')); os.symlink(elsewhere, os.path.join(self.image, 'xl-eyes.app'))
        with mock.patch.object(S, 'ATTACH', (self.attach,)), mock.patch.object(S, 'DETACH', (self.detach,)), self.assertRaisesRegex(S.UpdateError, 'does not hold the app'):
            S.unpack(self.dmg, self.stage)
        self.assertEqual(self.said(), ['attach', 'detach']); self.assertEqual(listing(self.stage), {})

    def test_a_renamed_app_is_staged_as_itself_and_put_back_under_its_name(self):
        box = os.path.join(self.tmp.name, 'Applications'); tree(box, {'My eyes.app/Contents/MacOS/xl-eyes': 'old'})
        lay = S.layout(os.path.join(box, 'My eyes.app', 'Contents', 'MacOS', 'xl-eyes'), 'darwin')
        with mock.patch.object(S, 'ATTACH', (self.attach,)), mock.patch.object(S, 'DETACH', (self.detach,)), mock.patch.object(S, 'why_not', return_value=''), \
                mock.patch.object(S, 'others', return_value=[]), mock.patch.object(S, 'layout', return_value=lay), mock.patch.object(P, 'cache_dir', return_value=os.path.join(self.tmp.name, 'c')), \
                mock.patch.object(S, 'self_test', return_value=(True, '')), mock.patch.object(S, 'ask_version', return_value='9'):
            st = S.stage(archive=self.dmg, sha256=S.sha256_of(self.dmg))
        S._MINE.clear()
        self.assertEqual(st['pairs'], [['xl-eyes.app', 'My eyes.app']]); self.assertEqual(st['exe'], os.path.join('My eyes.app', 'Contents', 'MacOS', 'xl-eyes'))
        self.assertEqual(st['new_exe'], os.path.join(box, S.STAGE, 'xl-eyes.app', 'Contents', 'MacOS', 'xl-eyes'))


class Edges(unittest.TestCase):
    def test_what_is_and_is_not_a_packaged_copy(self):
        j = lambda *parts: os.path.join(os.path.abspath(os.sep), *parts)
        self.assertIsNone(S.layout(j('A', 'x.app', 'Contents', 'Resources', 'xl-eyes'), 'darwin'))        # not in MacOS
        self.assertIsNone(S.layout(j('A', 'x.app', 'Stuff', 'MacOS', 'xl-eyes'), 'darwin'))              # not under Contents
        self.assertEqual(S.layout(j('A', 'X.APP', 'Contents', 'MacOS', 'xl-eyes'), 'darwin')['entry'], 'X.APP')   # the Finder does not mind capitals

    def test_a_copy_on_a_volume_that_cannot_be_written_is_the_disk_image_wherever_it_is_mounted(self):
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(S.sys, 'platform', 'darwin'), mock.patch.object(S.os, 'access', return_value=False), \
                mock.patch.object(S, 'layout', return_value={'container': '/private/tmp/mounted here', 'exe': 'x', 'entry': 'x.app'}):
            with mock.patch.object(S, '_read_only', return_value=True):
                self.assertIn('disk image', S.why_not())
            with mock.patch.object(S, '_read_only', return_value=False):
                self.assertIn('cannot be written', S.why_not())
        with mock.patch.object(P, 'frozen', return_value=True), mock.patch.object(S, 'layout', return_value={'container': '/x', 'exe': 'x', 'entry': None}), \
                mock.patch.object(S.os, 'access', return_value=True), mock.patch.object(S.shutil, 'disk_usage', side_effect=OSError('not told')):
            self.assertEqual(S.why_not(), '')                 # free space that cannot be read is not a reason to refuse
        self.assertGreater(S.NEED_FREE, 300 * 1000 * 1000)    # three copies of the tool, for a moment

    def test_the_family_of_this_process_is_its_parents_and_everything_under_it(self):
        exe = '/Applications/xl-eyes.app/Contents/MacOS/xl-eyes'; me = os.getpid()
        # the launcher (same executable) started this process; a grandchild is listed BEFORE its parent; a look-alike by name is another program
        ps = '\n'.join(['  903   902 %s' % exe, '  902 %5d %s' % (me, exe), '  400     1 %s' % exe, '%5d   400 %s' % (me, exe), '  700     1 %s' % exe,
                        '  800     1 /Applications/Other.app/Contents/MacOS/xl-eyes'])
        with mock.patch.object(S.sys, 'platform', 'darwin'), mock.patch.object(S.subprocess, 'run', return_value=mock.Mock(stdout=ps)), \
                mock.patch.object(S.os.path, 'realpath', side_effect=lambda p: p):
            self.assertEqual(S.others(exe), [700])
        with mock.patch.object(S.sys, 'platform', 'win32'), mock.patch.object(S.subprocess, 'run', return_value=mock.Mock(stdout=ps)), \
                mock.patch.object(S.os.path, 'realpath', side_effect=lambda p: p):
            self.assertEqual(S.others(exe), [])               # Windows is not asked at all: there the move itself is refused

    def test_alive_at_its_edges(self):
        if os.name != 'nt':
            with mock.patch.object(S.os, 'kill', side_effect=PermissionError()):
                self.assertTrue(S.alive(4242))                # somebody else's process is a process
            with mock.patch.object(S.subprocess, 'run', side_effect=OSError('no ps')):
                self.assertTrue(S.alive(os.getpid()))         # it answers and its state cannot be asked: running
            with mock.patch.object(S.subprocess, 'run', return_value=mock.Mock(returncode=1, stdout='')):
                self.assertFalse(S.alive(os.getpid()))        # gone between the two questions

    def test_hidden_files_are_no_entries_and_a_link_is_copied_as_a_link(self):
        with tempfile.TemporaryDirectory() as d:
            src, box = os.path.join(d, 'src'), os.path.join(d, 'box')
            tree(src, {'xl-eyes.exe': 'x', '_internal/a': 'x', '.DS_Store': 'x', 'notes.txt': 'x'}); tree(box, {'.DS_Store': 'x', 'xl-eyes.exe': 'old'})
            self.assertEqual(S._pairs(src, box, {'entry': None}), [['_internal'] * 2, ['xl-eyes.exe'] * 2])
            if os.name != 'nt':
                tree(d, {'target.txt': 'the target'}); os.symlink(os.path.join(d, 'target.txt'), os.path.join(src, 'a link'))
                S._copy(os.path.join(src, 'a link'), os.path.join(box, 'a link'))
                self.assertTrue(os.path.islink(os.path.join(box, 'a link')))


class TheServerSide(unittest.TestCase):
    def setUp(self):
        saved = dict(U._run); self.addCleanup(lambda: U._run.update(saved))
        U._run.update(state='idle', log='', rc=None, how=None)
        p = mock.patch.object(P, 'frozen', return_value=True); p.start(); self.addCleanup(p.stop)

    def test_a_second_click_starts_no_second_update(self):
        import threading
        go = threading.Event(); calls = []
        def stage(info, say=None):
            calls.append(1); go.wait(10); raise S.UpdateError('stopped by the test')
        with mock.patch.object(S, 'stage', side_effect=stage), mock.patch.object(U, 'check', return_value={'update': 'x'}):
            U._run.update(log='what the last try said')
            first = U.gui_update(['f'], {})
            self.assertEqual((first['state'], first['how'], first['log']), ('running', 'download', ''))     # a new try starts with a clean log
            for _ in range(100):
                if calls:
                    break
                time.sleep(0.02)
            second = U.gui_update(['f'], {})                  # the page asked again while the first is at work
            self.assertEqual(second['state'], 'running')
            go.set()
            for _ in range(200):
                if U.run_status()['state'] != 'running':
                    break
                time.sleep(0.02)
        self.assertEqual(len(calls), 1)
        r = U.run_status(); self.assertEqual(r['state'], 'failed'); self.assertIn('stopped by the test', r['log'])

    def test_progress_is_kept_when_it_fails_and_only_a_count_rewrites_a_count(self):
        def stage(info, say=None):
            say('downloading xl-eyes-9.dmg'); say('downloading: 3 MB of 40', replace=True); say('downloading: 40 MB of 40', replace=True)
            say('unpacking'); say('testing: 1 of 13', replace=True)
            raise S.UpdateError('the new copy did not pass its own test')
        with mock.patch.object(S, 'stage', side_effect=stage), mock.patch.object(U, 'check', return_value={'update': 'x'}):
            U.gui_update(['f'], {})
            for _ in range(200):
                if U.run_status()['state'] != 'running':
                    break
                time.sleep(0.02)
        self.assertEqual(U.run_status()['log'].split('\n'), ['downloading xl-eyes-9.dmg', 'downloading: 40 MB of 40', 'unpacking', 'testing: 1 of 13', 'the new copy did not pass its own test'])

    def test_a_cached_answer_that_names_no_build_is_asked_again(self):
        keep = dict(U._state); self.addCleanup(lambda: U._state.update(keep))
        U._state.update(status='done', result={'newer': True, 'update': None})
        with mock.patch.object(U, 'check', return_value={'update': 'https://x', 'release': '9'}) as asked, mock.patch.object(S, 'stage', side_effect=S.UpdateError('x')) as stage:
            U.gui_update(['f'], {})
            for _ in range(200):
                if U.run_status()['state'] != 'running':
                    break
                time.sleep(0.02)
        asked.assert_called_once(); self.assertEqual(stage.call_args[0][0]['update'], 'https://x')

    def test_what_the_window_is_told_about_a_packaged_copy(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(P, 'cache_dir', return_value=d), mock.patch.object(S, 'layout', return_value=None):
            st = U.status()                                   # the real why_not and last_result, as on the first /api/version of every packaged copy
            self.assertEqual((st['frozen'], st['in_place'], st['last'], st['checkout']), (True, False, None, None)); self.assertIn('not laid out', st['why_not'])
            self.assertEqual((st['command'], st['pip'], st['releases_url']), (U.RELEASES_URL,) * 3)     # no pip line, no command to copy: the releases page

    def test_github_out_of_reach_is_not_up_to_date_and_a_file_from_disk_asks_nobody(self):
        out = io.StringIO()
        with mock.patch.object(U, 'check', return_value={'installed': '8', 'error': 'release: timed out', 'main': None, 'release': None, 'newer': False}), \
                mock.patch.object(U, 'checkout', return_value=None), mock.patch.object(S, 'stage', side_effect=AssertionError('staged')), mock.patch('sys.stdout', out):
            self.assertEqual(U.main([]), 2)
        self.assertIn('could not reach GitHub', out.getvalue()); self.assertNotIn('up to date', out.getvalue())
        with mock.patch.object(U, 'check', side_effect=AssertionError('GitHub was asked')), mock.patch.object(S, 'why_not', return_value=''), \
                mock.patch.object(S, 'stage', return_value={'version': '9', 'container': 'x'}), mock.patch.object(S, 'launch_finish'), mock.patch.object(S, 'took_over', return_value=True), \
                mock.patch('sys.stdout', io.StringIO()):
            self.assertEqual(U.main(['--from-file', 'x.dmg', '--sha256', 'f' * 64]), 0)

    def test_the_setting_that_counts_release_candidates_is_exactly_1(self):
        for value, want in (('1', True), ('0', False), ('', False), ('true', False)):
            with mock.patch.dict(os.environ, {'PXRD_UPDATE_PRE': value}):
                self.assertIs(U.pre_releases(), want, value)
