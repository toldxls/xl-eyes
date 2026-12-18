"""The GUI's page scripts, driven in jsdom against a live test server (tests/js/tb_flows.mjs).

    (cd tests/js && npm install)      # once: jsdom, dev-only, never shipped
    python3 -m unittest tests.test_gui_js -v

Skipped where node or jsdom is missing. Each flow is a state bug a review found in the browser code, which the Flask
test client cannot reach: picks of one probe file carried to the next, the sheet panel left on the last file, a typed
sheet keeping a block number, a folder switch keeping the hidden picks, one save timer for every tab; the Bond valence tab's
site options (a column's own R0, a row's composition) reaching the table and its note.
"""
import json, os, shutil, subprocess, tempfile, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
JS = os.path.join(HERE, 'js')
PROBE = 'pt,CaO,Al2O3,SiO2\n1,20.16,36.65,43.19\n2,20.20,36.60,43.20\n3,20.10,36.70,43.10\n'


def _node():
    return shutil.which('node')


@unittest.skipUnless(_node() and os.path.isdir(os.path.join(JS, 'node_modules', 'jsdom')), 'node / jsdom not installed (cd tests/js && npm install)')
class TablesFlows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from werkzeug.serving import make_server
        from pxrd_review.gui import review_gui as G
        cls.G = G
        G._ALLOWED_HOSTS = set(); G._AUTH_TOKEN = None
        cls.tmp = tempfile.mkdtemp(prefix='guijs_')
        for name in ('probe.csv', 'probe2.csv'):
            with open(os.path.join(cls.tmp, name), 'w', encoding='utf-8') as f:
                f.write(PROBE)
        from tests.test_tables import RUTILE
        with open(os.path.join(cls.tmp, 'rutile.cif'), 'w', encoding='utf-8') as f:
            f.write(RUTILE)
        cls.tmp2 = _state_fixtures(cls.tmp)
        assert G.ms_set_folder(cls.tmp)
        if G.MS['athread']:
            G.MS['athread'].join(30)
        cls.srv = make_server('127.0.0.1', 0, G.app, threaded=True)
        cls.th = threading.Thread(target=cls.srv.serve_forever, daemon=True); cls.th.start()
        url = 'http://127.0.0.1:%d' % cls.srv.server_port
        p = subprocess.run([_node(), os.path.join(JS, 'tb_flows.mjs'), url, cls.tmp2], capture_output=True, text=True, timeout=120, cwd=JS)
        cls.err = p.stderr[-2000:]
        try:
            cls.res = json.loads(p.stdout or '{}')
        except ValueError:
            cls.res = {'_error': {'ok': False, 'detail': (p.stdout or '')[-1500:] + cls.err}}

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True); shutil.rmtree(cls.tmp2, ignore_errors=True)

    def test_state_flows(self):
        # what is remembered belongs to a folder, a file or a paper, and goes when that changes; the Bond valence tab writes its own workbook
        self.assertNotIn('_error', self.res, self.res.get('_error'))
        for name in ('bv_workbook_from_its_own_tab', 'symmetry_code_label_is_text', 'gd_mode_restored_with_its_field', 'epma_means_follow_the_file',
                     'typed_value_loses_its_mark', 'second_paper_starts_empty', 'another_folder_starts_clean'):
            with self.subTest(flow=name):
                self.assertIn(name, self.res, (self.res, self.err))
                self.assertTrue(self.res[name]['ok'], self.res[name]['detail'])

    def test_flows(self):
        self.assertNotIn('_error', self.res, self.res.get('_error'))
        want = ('sidebar_file_change_clears_picks', 'same_file_keeps_picks', 'typed_sheet_clears_block_and_range', 'sheet_panel_follows_the_file',
                'late_sheet_reply_ignored', 'folder_switch_clears_hidden_picks', 'per_tab_save_timers',
                'bv_column_click_sets_site_params', 'bv_row_click_sets_composition', 'bv_site_options_clear')
        for name in want:
            with self.subTest(flow=name):
                self.assertIn(name, self.res, (self.res, self.err))
                self.assertTrue(self.res[name]['ok'], self.res[name]['detail'])


@unittest.skipUnless(_node() and os.path.isdir(os.path.join(JS, 'node_modules', 'jsdom')), 'node / jsdom not installed (cd tests/js && npm install)')
class AppFlows(unittest.TestCase):
    """The review page and the Manuscript mode (tests/js/app_flows.mjs): which record a click is saved under while the next
    entry / paper is still loading, and what the page says a run writes."""
    WANT = ('verdict_while_next_entry_loads_goes_to_its_own_entry', 'next_entry_opens_with_its_own_record', 'pending_save_survives_the_next_entry',
            'radiation_flag_written_only_beside_a_matched_cell', 'docx_view_rendered_again_on_reopen', 'entry_poll_survives_a_failed_request',
            'folder_chip_follows_the_mode_on_screen', 'manuscript_poll_survives_a_failed_request', 'ms_verdict_while_next_paper_loads_goes_to_its_own_paper',
            'ms_next_paper_opens_with_its_own_record', 'ms_companion_click_while_next_paper_loads', 'ms_run_reply_goes_to_the_paper_that_ran',
            'ms_view_rendered_again_on_reopen', 'ms_run_without_a_copy_says_so',
            'ms_only_citation_findings_of_a_docx_are_comments', 'information_lines_are_not_findings',
            'packaged_build_updates_in_place_or_offers_the_download', 'mindat_key_is_set_in_the_window')

    @classmethod
    def setUpClass(cls):
        from docx import Document
        from werkzeug.serving import make_server
        from pxrd_review.gui import review_gui as G
        G._ALLOWED_HOSTS = set(); G._AUTH_TOKEN = None
        cls.tmp = tempfile.mkdtemp(prefix='guijs_app_')
        cited = ['Testite is common (Marlow 2019; Pender 2020). Quill (1977) reported it.', 'References',
                 'Marlow, A. (2019) A title. Journal 1, 1–2.', 'Pender, B. (2020) A title. Journal 2, 3–4.', 'Rudge, C. (2001) Never cited. Journal 3, 5–6.']
        for name, paras in (('alpha', cited), ('beta', cited), ('plain', ['Testite is a mineral. Nothing is cited here and nothing is listed.'])):
            d = Document()
            for t in paras:
                d.add_paragraph(t)
            d.save(os.path.join(cls.tmp, name + '.docx'))
        assert G.ms_set_folder(cls.tmp)
        if G.MS['athread']:
            G.MS['athread'].join(30)
        cls.srv = make_server('127.0.0.1', 0, G.app, threaded=True)
        cls.th = threading.Thread(target=cls.srv.serve_forever, daemon=True); cls.th.start()
        p = subprocess.run([_node(), os.path.join(JS, 'app_flows.mjs'), 'http://127.0.0.1:%d' % cls.srv.server_port], capture_output=True, text=True, timeout=120, cwd=JS)
        cls.err = p.stderr[-2000:]
        try:
            cls.res = json.loads(p.stdout or '{}')
        except ValueError:
            cls.res = {'_error': {'ok': False, 'detail': (p.stdout or '')[-1500:] + cls.err}}

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_flows(self):
        self.assertNotIn('_error', self.res, self.res.get('_error'))
        for name in self.WANT:
            with self.subTest(flow=name):
                self.assertIn(name, self.res, (self.res, self.err))
                self.assertTrue(self.res[name]['ok'], self.res[name]['detail'])


def _state_fixtures(folder):
    """More of the Tables flows' folder — a .cif whose bond carries a symmetry code that is no n_klm, a data file that is no
    analysis, two one-line papers for the 'from paper' list — and a second folder (returned) for the folder switch."""
    import docx
    from tests.test_tables import RUTILE
    with open(os.path.join(folder, 'oddcode.cif'), 'w', encoding='utf-8') as f:
        f.write(RUTILE.replace('data_rutile', 'data_oddcode').replace('Ti1 O1 1.9800(5) 3_555', "Ti1 O1 1.9800(5) '<i id=injected>3</i>'"))
    with open(os.path.join(folder, 'notes.csv'), 'w', encoding='utf-8') as f:
        f.write('sample,remark\nA,none\n')
    for name in ('testite', 'otherite'):
        d = docx.Document(); d.add_paragraph('%s, a new mineral.' % name.capitalize()); d.save(os.path.join(folder, name + '.docx'))
    other = tempfile.mkdtemp(prefix='guijs2_')
    with open(os.path.join(other, 'probe.csv'), 'w', encoding='utf-8') as f:
        f.write(PROBE)
    with open(os.path.join(other, 'rutile.cif'), 'w', encoding='utf-8') as f:
        f.write(RUTILE)
    return other


@unittest.skipUnless(_node() and os.path.isdir(os.path.join(JS, 'node_modules', 'jsdom')), 'node / jsdom not installed (cd tests/js && npm install)')
class SpectrumFlows(unittest.TestCase):
    """The spectrum window's page script (tests/js/sp_flows.mjs): two folders that each hold a spectrum of the same name."""
    @classmethod
    def setUpClass(cls):
        from werkzeug.serving import make_server
        from pxrd_review.gui import review_gui as G
        from pxrd_review import omnic_lib as OL, rruff as RRF
        from tests.test_spectrum import synth, TRUTH
        import docx
        G._ALLOWED_HOSTS = set(); G._AUTH_TOKEN = None
        cls.tmp, cls.tmp2, cls.mem = (tempfile.mkdtemp(prefix=p) for p in ('guisp_', 'guisp2_', 'rrmem_'))
        cls._keep = (OL.REMEMBER, OL.SEARCH_ROOTS, os.environ.pop('PXRD_RRUFF_DIR', None), os.environ.get('PXRD_RRUFF_STORE'))
        OL.REMEMBER, OL.SEARCH_ROOTS = os.path.join(cls.mem, 'remember.txt'), ()            # the machine's own library stays out of the test
        os.environ['PXRD_RRUFF_STORE'] = os.path.join(cls.mem, 'nostore'); RRF._STORE.clear(); OL._OPEN.clear()
        x, y, _ = synth(21, TRUTH, lo=300, hi=1300, base=lambda v: 400 + 0.3 * v, spikes=3)
        x2, y2, _ = synth(5, [dict(c, pos=c['pos'] + 60.0, height=c['height'] * 3) for c in TRUTH], lo=300, hi=1300, base=lambda v: 100.0)
        for folder, xs, ys in ((cls.tmp, x, y), (cls.tmp2, x2, y2)):
            with open(os.path.join(folder, 'testite raman.txt'), 'w', encoding='utf-8') as f:
                f.write(''.join('%.2f\t%.3f\n' % r for r in zip(xs, ys)))
        d = docx.Document()
        d.add_paragraph('The ν1 (UO2)2+ symmetric stretching vibration is present as a very strong band at 832 cm–1 with a shoulder at 846 cm–1. '
                        'A weak band at 880 cm–1 is assigned to the ν3 (UO2)2+ antisymmetric stretching vibration.')
        d.save(os.path.join(cls.tmp, 'testite.docx'))
        assert G.ms_set_folder(cls.tmp)
        if G.MS['athread']:
            G.MS['athread'].join(60)
        cls.srv = make_server('127.0.0.1', 0, G.app, threaded=True)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        p = subprocess.run([_node(), os.path.join(JS, 'sp_flows.mjs'), 'http://127.0.0.1:%d' % cls.srv.server_port, cls.tmp, cls.tmp2],
                           capture_output=True, text=True, timeout=240, cwd=JS)
        cls.err = p.stderr[-2000:]
        try:
            cls.res = json.loads(p.stdout or '{}')
        except ValueError:
            cls.res = {'_error': {'ok': False, 'detail': (p.stdout or '')[-1500:] + cls.err}}

    @classmethod
    def tearDownClass(cls):
        from pxrd_review import omnic_lib as OL
        cls.srv.shutdown()
        OL.REMEMBER, OL.SEARCH_ROOTS = cls._keep[0], cls._keep[1]; OL._OPEN.clear()
        if cls._keep[2]:
            os.environ['PXRD_RRUFF_DIR'] = cls._keep[2]
        if cls._keep[3] is None:
            os.environ.pop('PXRD_RRUFF_STORE', None)
        else:
            os.environ['PXRD_RRUFF_STORE'] = cls._keep[3]
        for f in (cls.tmp, cls.tmp2, cls.mem):
            shutil.rmtree(f, ignore_errors=True)

    def test_flows(self):
        self.assertNotIn('_error', self.res, self.res.get('_error'))
        for name in ('stated_lines_follow_the_manuscript', 'another_folder_stops_the_window', 'kept_fit_goes_back_onto_its_own_curve_only',
                     'opened_here_fit_follows_the_window'):
            with self.subTest(flow=name):
                self.assertIn(name, self.res, (self.res, self.err))
                self.assertTrue(self.res[name]['ok'], self.res[name]['detail'])


if __name__ == '__main__':
    unittest.main()
