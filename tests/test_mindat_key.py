"""The Mindat API key, set from the window (⚙ settings): pasted, checked with Mindat, kept in the tool's state folder.

What is held here: only something shaped like a key is taken; Mindat is asked before a key is saved, and a key it
refuses is not saved; the key file is the owner's alone and is never written through a link; the key is never sent back
to the page — nor anywhere but Mindat's API; a key set in the environment is not overridden or removed from here.
"""
import io, json, os, stat, tempfile, time, unittest, urllib.error
from unittest import mock

from pxrd_review import mindat as M

KEY = '0123456789abcdef0123456789abcdef'


class TheKey(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.keyfile = os.path.join(self.tmp.name, 'state', '.mindat_key')
        for p in (mock.patch.object(M, 'KEYFILE', self.keyfile), mock.patch.dict(os.environ, {}, clear=False)):
            p.start(); self.addCleanup(p.stop)
        os.environ.pop('MINDAT_API_KEY', None)

    def test_what_is_taken_for_a_key(self):
        for text in (KEY, '  ' + KEY + '\n', '"%s"' % KEY, "'%s'" % KEY, 'Token ' + KEY, 'token  ' + KEY):
            self.assertEqual(M.clean_key(text), KEY, text)
        for text in ('', None, 'short', KEY[:15], KEY + ' ' + KEY, 'https://api.mindat.org/' + KEY, KEY + '\nAuthorization: x', KEY + ';rm', 'a' * 129, 12345):
            self.assertIsNone(M.clean_key(text), text)

    def test_saved_for_the_owner_alone_and_never_through_a_link(self):
        self.assertIsNone(M.key_source()); self.assertIsNone(M.api_key()); self.assertEqual(M.key_hint(), '')
        self.assertEqual(M.save_key(KEY), self.keyfile)                       # the state folder is made if it is not there
        self.assertEqual((M.key_source(), M.api_key()), ('file', KEY))
        self.assertEqual(M.key_hint(), '…cdef'); self.assertNotIn(KEY[:20], M.key_hint())
        if os.name != 'nt':
            self.assertEqual(stat.S_IMODE(os.stat(self.keyfile).st_mode), 0o600)
        other = 'f' * 32
        M.save_key(other); self.assertEqual(M.api_key(), other)               # another key replaces it, whole
        self.assertEqual(os.listdir(os.path.dirname(self.keyfile)), ['.mindat_key'])
        if os.name != 'nt':
            # a link where the key file (or its half-written twin) should be: the link is replaced, its target untouched
            target = os.path.join(self.tmp.name, 'elsewhere.txt')
            for name in (self.keyfile, self.keyfile + '.part'):
                with open(target, 'w') as f:
                    f.write('not the key file')
                if os.path.lexists(name):
                    os.unlink(name)
                os.symlink(target, name)
                M.save_key(KEY)
                with open(target) as f:
                    self.assertEqual(f.read(), 'not the key file', name)
                self.assertFalse(os.path.islink(self.keyfile)); self.assertEqual(M.api_key(), KEY)
        self.assertTrue(M.remove_key()); self.assertIsNone(M.key_source()); self.assertFalse(M.remove_key())

    def test_the_environment_wins_and_is_said_to(self):
        M.save_key(KEY)
        with mock.patch.dict(os.environ, {'MINDAT_API_KEY': ' ' + 'e' * 32 + ' '}):
            self.assertEqual((M.key_source(), M.api_key(), M.key_hint()), ('env', 'e' * 32, '…eeee'))
        with mock.patch.dict(os.environ, {'MINDAT_API_KEY': '   '}):
            self.assertEqual(M.key_source(), 'file')                           # set to nothing is not set

    def test_mindat_is_asked_and_only_mindat(self):
        asked = []
        def opener(answer):
            def open_(req, timeout=None):
                asked.append((req.full_url, dict(req.header_items())))
                if isinstance(answer, Exception):
                    raise answer
                return io.BytesIO(b'{}')
            return mock.patch.object(M._OPENER, 'open', open_)
        with opener(None):
            self.assertEqual(M.check_key(KEY), ('ok', ''))
        url, headers = asked[0]
        self.assertTrue(url.startswith(M.BASE + '/')); self.assertNotIn(KEY, url)          # the key is in the header, never in the address
        self.assertEqual(headers.get('Authorization'), 'Token ' + KEY)
        err = lambda code: urllib.error.HTTPError(M.BASE, code, 'x', {}, io.BytesIO(b''))
        for answer, want in ((err(401), 'refused'), (err(403), 'refused'), (err(500), 'unreachable'), (err(429), 'unreachable'),
                             (urllib.error.URLError('no route'), 'unreachable'), (TimeoutError('timed out'), 'unreachable')):
            with opener(answer):
                self.assertEqual(M.check_key(KEY)[0], want, answer)                           # a key Mindat cannot be asked about is not thereby a bad key
        self.assertTrue(all(u.startswith(M.BASE + '/') for u, _ in asked))


class TheWindow(unittest.TestCase):
    def setUp(self):
        from pxrd_review.gui import review_gui as G
        self.G = G
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.keyfile = os.path.join(self.tmp.name, '.mindat_key')
        keep = (G._ALLOWED_HOSTS, G._AUTH_TOKEN); G._ALLOWED_HOSTS, G._AUTH_TOKEN = set(), None
        self.addCleanup(lambda: (setattr(G, '_ALLOWED_HOSTS', keep[0]), setattr(G, '_AUTH_TOKEN', keep[1])))
        G._MINDAT_JOB.update(state='idle', text='')
        for p in (mock.patch.object(M, 'KEYFILE', self.keyfile), mock.patch.dict(os.environ, {}, clear=False)):
            p.start(); self.addCleanup(p.stop)
        os.environ.pop('MINDAT_API_KEY', None)
        self.c = G.app.test_client()

    def asked(self, verdict):
        return mock.patch.object(M, 'check_key', return_value=verdict)

    def test_a_key_is_checked_then_saved_and_never_sent_back(self):
        r = self.c.get('/api/mindat/key').get_json()
        self.assertEqual((r['source'], r['hint'], r['refresh']['state']), (None, '', 'idle')); self.assertIn('state', r['cache'])
        with self.asked(('ok', '')) as chk:
            resp = self.c.post('/api/mindat/key', json={'key': '  Token %s \n' % KEY})
        r = resp.get_json()
        self.assertEqual((resp.status_code, r['ok'], r['source'], r['hint'], r['checked']), (200, True, 'file', '…cdef', True))
        chk.assert_called_once_with(KEY); self.assertIn('accepted', r['note'])
        self.assertEqual(M.api_key(), KEY)
        for answer in (resp.data, self.c.get('/api/mindat/key').data):
            self.assertNotIn(KEY.encode(), answer); self.assertNotIn(KEY[:12].encode(), answer)      # only where it comes from and its last four characters

    def test_a_key_mindat_refuses_is_not_saved_and_what_is_no_key_is_not_asked_about(self):
        with self.asked(('refused', 'HTTP 401')):
            resp = self.c.post('/api/mindat/key', json={'key': KEY})
        self.assertEqual(resp.status_code, 400); self.assertIn('not saved', resp.get_json()['error']); self.assertFalse(os.path.exists(self.keyfile))
        M.save_key('f' * 32)                                                    # … and a key that was there stays
        with self.asked(('refused', 'HTTP 401')):
            self.c.post('/api/mindat/key', json={'key': KEY})
        self.assertEqual(M.api_key(), 'f' * 32)
        with mock.patch.object(M, 'check_key', side_effect=AssertionError('Mindat was asked')):
            for bad in ({}, {'key': ''}, {'key': 'not a key'}, {'key': KEY + ' ' + KEY}, {'key': ['x']}):
                resp = self.c.post('/api/mindat/key', json=bad)
                self.assertEqual(resp.status_code, 400, bad); self.assertIn('not a Mindat API key', resp.get_json()['error'])
        self.assertEqual(M.api_key(), 'f' * 32)

    def test_mindat_out_of_reach_the_key_is_saved_and_said_to_be_unchecked(self):
        with self.asked(('unreachable', 'no route')):
            r = self.c.post('/api/mindat/key', json={'key': KEY}).get_json()
        self.assertEqual((r['ok'], r['checked'], M.api_key()), (True, False, KEY)); self.assertIn('could not be reached', r['note'])

    def test_a_key_from_the_environment_is_not_overridden_or_removed_here(self):
        with mock.patch.dict(os.environ, {'MINDAT_API_KEY': 'e' * 32}), mock.patch.object(M, 'check_key', side_effect=AssertionError('asked')):
            self.assertEqual(self.c.get('/api/mindat/key').get_json()['source'], 'env')
            resp = self.c.post('/api/mindat/key', json={'key': KEY})
            self.assertEqual(resp.status_code, 409); self.assertIn('MINDAT_API_KEY', resp.get_json()['error']); self.assertFalse(os.path.exists(self.keyfile))
            self.assertEqual(self.c.delete('/api/mindat/key').status_code, 409)

    def test_removed(self):
        M.save_key(KEY)
        r = self.c.delete('/api/mindat/key').get_json()
        self.assertEqual((r['ok'], r['source']), (True, None)); self.assertIn('removed', r['note']); self.assertFalse(os.path.exists(self.keyfile))
        self.assertIn('No key', self.c.delete('/api/mindat/key').get_json()['note'])

    def wait(self):
        for _ in range(300):
            r = self.c.get('/api/mindat/key').get_json()
            if r['refresh']['state'] != 'running':
                return r
            time.sleep(0.02)
        return r

    def test_refresh_now(self):
        import threading
        with mock.patch.object(M, 'refresh', side_effect=AssertionError('refreshed without a key')):
            resp = self.c.post('/api/mindat/refresh')
            self.assertEqual(resp.status_code, 400); self.assertIn('key is needed', resp.get_json()['error'])
        M.save_key(KEY)
        go = threading.Event(); calls = []
        def refresh(verbose=True, localities=True):
            calls.append((verbose, localities)); go.wait(10)
            return {'minerals': {'a': 1, 'b': 2}, 'groups': {'g': 1}}
        with mock.patch.object(M, 'refresh', side_effect=refresh):
            first = self.c.post('/api/mindat/refresh').get_json()
            self.assertEqual(first['refresh']['state'], 'running')
            again = self.c.post('/api/mindat/refresh').get_json()                # asked again while it is at work: no second one
            self.assertEqual(again['refresh']['state'], 'running')
            go.set(); r = self.wait()
        self.assertEqual(calls, [(False, False)])                               # quiet, and without the two-minute locality sweep
        self.assertEqual(r['refresh'], {'state': 'done', 'text': 'refreshed: 2 minerals, 1 groups'})
        with mock.patch.object(M, 'refresh', side_effect=RuntimeError('HTTP 401 for the key ' + KEY)):
            self.c.post('/api/mindat/refresh'); r = self.wait()
        self.assertEqual(r['refresh']['state'], 'failed'); self.assertIn('unchanged', r['refresh']['text'])
        self.assertNotIn(KEY, r['refresh']['text'])                              # whatever an error quotes, the key is not shown


if __name__ == '__main__':
    unittest.main()
