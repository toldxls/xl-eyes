"""The GUI and a folder that is not a batch: asked about, never indexed by accident; with nothing to open it starts on the chooser."""
import os, sys, json, shutil, tempfile, unittest
from unittest import mock


class FolderGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pxrd_review.gui import review_gui as G
        from pxrd_review import cli
        cls.G = G; cls.cli = cli
        G._ALLOWED_HOSTS = set()
        cls.tmp = tempfile.mkdtemp(prefix='guifolder_')
        cls._mem = cli.MEM; cli.MEM = os.path.join(cls.tmp, 'last.json')
        cls._tmpf = cli._is_temp; cli._is_temp = lambda f: False                 # these batches live in a temp dir
        cls.batch = os.path.join(cls.tmp, 'Part 1'); os.makedirs(cls.batch)
        cls.root = os.path.join(cls.tmp, 'corpus')
        for i in range(12):                                              # a corpus root: documents in many subfolders
            d = os.path.join(cls.root, 'reviewer %d' % (i % 4)); os.makedirs(d, exist_ok=True)
            open(os.path.join(d, 'I%06d(Testite).docx' % i), 'w').close()
        cls.c = G.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.cli.MEM = cls._mem; cls.cli._is_temp = cls._tmpf
        cls.G.STATE['choose'] = None; cls.G._ALLOWED_HOSTS = set(); cls.G._AUTH_TOKEN = None
        shutil.rmtree(cls.tmp, ignore_errors=True)


    def test_update_relaunches_on_the_open_folder(self):
        # issue #13: a GUI started on the chooser (no folder) or on a broad folder, then pointed at a batch, comes back on THAT batch
        G = self.G
        saved = (G.STATE.get('folder'), G.STATE.get('order'), G.MS.get('folder'))
        try:
            # the review side counts as open only with entries: a papers folder sets STATE['folder'] too, with none
            G.STATE['folder'] = self.batch; G.STATE['order'] = []; G.MS['folder'] = None
            self.assertEqual(G._relaunch_argv(['--port', '8123']), ['--port', '8123'])
            G.STATE['order'] = ['entry1']
            self.assertEqual(G._relaunch_argv(['--port', '8123', '--no-auto-exit']), [self.batch, '--open-anyway', '--port', '8123', '--no-auto-exit'])
            self.assertEqual(G._relaunch_argv([self.root, '--out', '/x', '--import-triage', 'r.txt']), [self.batch, '--open-anyway'])   # --out was the root's
            self.assertEqual(G._relaunch_argv([self.batch, '--out', '/x']), [self.batch, '--open-anyway', '--out', '/x'])
            G.STATE['folder'] = None; G.MS['folder'] = self.root
            self.assertEqual(G._relaunch_argv([]), [self.root, '--open-anyway', '--manuscript'])
            G.MS['folder'] = None
            self.assertEqual(G._relaunch_argv(['--port', '8123']), ['--port', '8123'])        # nothing open: as launched
        finally:
            G.STATE['folder'], G.STATE['order'], G.MS['folder'] = saved

    def test_survey(self):
        G = self.G
        sv = G.folder_survey(self.root)
        self.assertEqual((sv['docx'], sv['dirs'], sv['broad']), (12, 4, False))
        with mock.patch.object(G, 'SURVEY_MAX_DOCX', 10):
            sv = G.folder_survey(self.root)
            self.assertTrue(sv['broad'] and sv['capped']); self.assertIn('more than 10 documents', sv['why'])
        self.assertTrue(G.folder_survey(os.path.expanduser('~'))['broad'])       # a home folder, however few documents it holds — and the look is bounded

    def test_out_of_time_is_not_a_large_tree(self):
        G = self.G
        # a slow (network) drive: the look runs out of time on a real batch. Below zero, not zero: Windows' clock ticks every
        # ~16 ms, and a look that fast measures as no time at all
        # a first read that WAITS (macOS asking whether the program may read the folder) is not the folder being slow
        # — whichever call makes that first read: the wait is on the folder, not on one function
        import time
        first = [True]; real_list, real_scan = os.listdir, os.scandir
        def wait_once():
            if first[0]:
                first[0] = False; time.sleep(0.7)
        def listing(p):
            wait_once(); return real_list(p)
        def scanning(p):
            wait_once(); return real_scan(p)
        with mock.patch.object(G, '_SURVEY_SECONDS', 0.5), mock.patch.object(os, 'listdir', listing), mock.patch.object(os, 'scandir', scanning):
            sv = G.folder_survey(self.root)
        self.assertFalse(sv['capped'] or sv['broad'], sv)
        with mock.patch.object(G, '_SURVEY_SECONDS', -1.0):
            sv = G.folder_survey(self.root)
        self.assertTrue(sv['broad'])                                         # still asked about …
        self.assertIn('could not be counted', sv['why']); self.assertNotIn('not a batch', sv['why'])   # … but never called what it is not

    def test_entry_actions_without_a_folder_say_so(self):
        G = self.G
        folder, G.STATE['out_dir'] = G.STATE['out_dir'], None
        try:
            for url in ('/api/rerun', '/api/rerun/I000001', '/api/triage/export'):
                r = self.c.post(url, json={})
                self.assertEqual(r.status_code, 409, url); self.assertIn('choose one first', json.loads(r.data)['error'])
        finally:
            G.STATE['out_dir'] = folder

    def test_a_foreign_host_is_refused_before_anything_else(self):
        G = self.G
        keep, G.STATE['out_dir'] = G.STATE['out_dir'], None
        G._ALLOWED_HOSTS = {'127.0.0.1:8000'}
        try:
            r = self.c.post('/api/rerun', json={}, headers={'Host': 'evil.example'})
            self.assertEqual(r.status_code, 403)                             # not the 409 that says whether a folder is open
            with G._inflight_lock:
                self.assertEqual(G._inflight, 0)                             # counted in, counted out
        finally:
            G._ALLOWED_HOSTS = set(); G.STATE['out_dir'] = keep

    def test_the_source_pool_never_climbs_into_the_home_folder(self):
        G = self.G
        home = os.path.join(self.tmp, 'home'); batch = os.path.join(home, 'batch'); os.makedirs(batch)
        open(os.path.join(home, 'paper.pdf'), 'w').close()
        with mock.patch.dict(os.environ, {'HOME': home, 'USERPROFILE': home}):
            self.assertIsNone(G._source_pool(batch))                         # a docx-only batch directly under home: no pool, not ALL of home
        pool = os.path.join(self.tmp, 'shared'); sub = os.path.join(pool, 'reviewer'); os.makedirs(sub)
        open(os.path.join(pool, 'paper.pdf'), 'w').close()
        self.assertEqual(G._source_pool(sub), pool)                          # the ordinary case still finds its pool

    def test_a_folder_of_hundreds_of_papers_is_asked_about(self):
        G = self.G
        crowd = os.path.join(self.tmp, 'articles'); os.makedirs(crowd)
        for i in range(12):
            open(os.path.join(crowd, 'paper%d.pdf' % i), 'w').close()
        self.assertEqual(G._ms_crowd(crowd), '')
        with mock.patch.object(G, 'SURVEY_MAX_DOCX', 10), mock.patch.object(G, 'ms_set_folder', return_value=True) as ms:
            self.assertIn('12 papers', G._ms_crowd(crowd))
            r = self.c.post('/api/ms/folder', json={'folder': crowd})
            self.assertEqual(r.status_code, 409); self.assertTrue(json.loads(r.data)['broad']); ms.assert_not_called()
            self.assertEqual(self.c.post('/api/ms/folder', json={'folder': crowd, 'confirm': True}).status_code, 200); ms.assert_called_once()

    def test_the_folder_route_asks_before_a_folder_that_is_not_a_batch(self):
        G = self.G
        with mock.patch.object(G, 'SURVEY_MAX_DOCX', 10), mock.patch.object(G, 'build_index') as bi, mock.patch.object(G, 'start_analysis'), \
                mock.patch.object(G.C, 'discover', return_value={'I000001': 'x'}):
            r = self.c.post('/api/folder', json={'folder': self.root})
            self.assertEqual(r.status_code, 409); d = json.loads(r.data)
            self.assertTrue(d['broad']); self.assertIn('holds more than 10 documents, in 4 subfolders', d['error']); self.assertIn('Open it all, or pick a batch?', d['error'])
            bi.assert_not_called()                                           # nothing was indexed
            G.C.discover.assert_not_called()                                 # … nor walked: discovery is the long part on such a folder
            r = self.c.post('/api/folder', json={'folder': self.root, 'confirm': True})   # on purpose: opened
            self.assertEqual(r.status_code, 200); bi.assert_called_once()
            self.assertEqual(self.cli._load()['gui'], os.path.abspath(self.root))     # and it is what the launcher reopens

    def test_a_bare_review_out_is_asked_about_as_the_folder_it_opens(self):
        # picking <root>/review_out opens <root>: it is <root> that is surveyed, and the question names it
        G = self.G
        ro = os.path.join(self.root, 'review_out'); os.makedirs(ro, exist_ok=True)
        found = lambda f: {} if os.path.basename(f) == 'review_out' else {'I000001': 'x'}
        try:
            with mock.patch.object(G, 'SURVEY_MAX_DOCX', 10), mock.patch.object(G, 'build_index') as bi, mock.patch.object(G, 'start_analysis'), \
                    mock.patch.object(G, '_opened'), mock.patch.object(G.C, 'discover', side_effect=found) as disc:
                r = self.c.post('/api/folder', json={'folder': ro})
                self.assertEqual(r.status_code, 409); d = json.loads(r.data)
                self.assertTrue(d['broad']); self.assertEqual(d['folder'], os.path.abspath(self.root))
                bi.assert_not_called()
                self.assertEqual([c.args[0] for c in disc.call_args_list], [ro])    # the parent was not walked either
                r = self.c.post('/api/folder', json={'folder': ro, 'confirm': True})
                self.assertEqual(r.status_code, 200); bi.assert_called_once_with(self.root, None)
            with mock.patch.object(G, 'build_index') as bi, mock.patch.object(G, 'start_analysis'), mock.patch.object(G, '_opened'), \
                    mock.patch.object(G.C, 'discover', side_effect=found):
                self.assertEqual(self.c.post('/api/folder', json={'folder': ro}).status_code, 200)      # a batch's review_out: opened unasked, as before
                bi.assert_called_once_with(self.root, None)
        finally:
            shutil.rmtree(ro, ignore_errors=True)

    def test_a_rerun_reads_the_papers_and_writes_the_folder_the_index_uses(self):
        G = self.G
        keep = {k: G.STATE.get(k) for k in ('folder', 'out_dir', 'pdf_root')}
        try:
            G.STATE.update(folder=self.batch, out_dir=os.path.join(self.batch, 'review_out'), pdf_root=None)
            cmd = G._annotate_cmd(['--id', 'I000001'])
            from pxrd_review import paths as P
            start = P.module_argv('pxrd_review.annotate_review')             # the module by name, without the working folder on its path
            self.assertEqual(cmd[:len(start)], start); self.assertNotIn('-m', start)
            self.assertEqual(cmd[len(start):], [self.batch, '--triage', os.path.join(self.batch, 'review_out', 'triage.json'), '--id', 'I000001'])
            pool = os.path.join(self.tmp, 'shared'); out = os.path.join(self.tmp, 'elsewhere')
            G.STATE.update(pdf_root=pool, out_dir=out)                       # papers paired from a pool above the folder, outputs kept elsewhere
            cmd = G._annotate_cmd([])
            self.assertEqual(cmd[cmd.index('--pdf-root') + 1], pool)
            self.assertEqual(cmd[cmd.index('--out') + 1], out)
            self.assertEqual(cmd[cmd.index('--triage') + 1], os.path.join(out, 'triage.json'))
        finally:
            G.STATE.update(keep)

    def test_nothing_to_open_starts_on_the_chooser(self):
        G = self.G
        self.cli._save('gui', self.batch)
        for argv, want in (([], 'Choose the entries folder.'), ([os.path.join(self.tmp, 'gone')], 'no longer exists')):
            G.STATE['choose'] = None
            with mock.patch.object(sys, 'argv', ['review_gui'] + argv + ['--no-browser']), mock.patch.object(G.app, 'run'), \
                    mock.patch.object(G, 'build_index') as bi, mock.patch.object(G.UPD, 'start'), mock.patch.object(G.threading, 'Thread'):
                G.main()
            G._ALLOWED_HOSTS = set(); G._AUTH_TOKEN = None                  # main() arms the host allowlist and the token: the test client has neither
            bi.assert_not_called()
            d = json.loads(self.c.get('/api/entries').data)
            self.assertIn(want, d['choose']['reason']); self.assertEqual(d['choose']['recent'], [os.path.abspath(self.batch)])
            self.assertEqual(d['entries'], [])
        # a corpus root given on the command line: the same screen, saying why, with the folder to open on purpose
        G.STATE['choose'] = None
        with mock.patch.object(G, 'SURVEY_MAX_DOCX', 10), mock.patch.object(sys, 'argv', ['review_gui', self.root, '--no-browser']), \
                mock.patch.object(G.app, 'run'), mock.patch.object(G, 'build_index') as bi, mock.patch.object(G.UPD, 'start'), mock.patch.object(G.threading, 'Thread'):
            G.main()
        G._ALLOWED_HOSTS = set(); G._AUTH_TOKEN = None
        bi.assert_not_called()
        ch = json.loads(self.c.get('/api/entries').data)['choose']
        self.assertTrue(ch['broad']); self.assertEqual(ch['folder'], os.path.abspath(self.root)); self.assertIn('Pick a batch, or open it all', ch['reason'])


if __name__ == '__main__':
    unittest.main()
