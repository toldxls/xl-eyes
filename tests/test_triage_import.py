"""The triage-report importer: another reviewer's triage_report.txt read back into verdicts."""
import os
import unittest
from pxrd_review.gui import review_gui as G

REPORT = """PXRD review — triage report
source folder : C:\\Users\\Rost\\Desktop\\MINERALNEW
generated     : 2026-09-09T11:44:05
entries       : 37 total | 35 marked reviewed
==============================================================================

PETERSITE-(Y)   (I002449)   [REVIEWED]
------------------------------------------------------------------------------
  [CONFIRMED   ] CELL: no exact cell match — closest off by Σ|Δ|=0.0560 Å over 3 axes — INVESTIGATE
↳ p
       note: MR-See table 2.

SUENOITE   (I003638)   [REVIEWED]
------------------------------------------------------------------------------
  [CONFIRMED   ] intensity_type: the powder pattern intensities were visually estimated (per the .pdf), so Intens
       note: MR- Intensity Type can only be I or P, Intensity Instrument is Visual.
  [dismissed   ] CELL: value match to a reported cell — 3/3 axes, direct, Σ|Δ|=0.0000 Å
↳ matches the p
  Accept decision : agree
  entry note: checked against the paper
"""


class ParseReport(unittest.TestCase):
    def test_blocks(self):
        b = G._parse_triage_report(REPORT)
        self.assertEqual([x['eid'] for x in b], ['I002449', 'I003638'])
        self.assertTrue(b[0]['reviewed'])
        self.assertEqual(b[0]['verdicts'][0]['verdict'], 'CONFIRMED')
        self.assertEqual(b[0]['verdicts'][0]['note'], 'MR-See table 2.')
        self.assertTrue(b[0]['verdicts'][0]['label'].startswith('CELL: no exact cell match'))
        self.assertIn('\n↳ p', b[0]['verdicts'][0]['label'])
        self.assertEqual(b[1]['accept'], 'agree')
        self.assertEqual(b[1]['note'], 'checked against the paper')
        self.assertEqual([v['verdict'] for v in b[1]['verdicts']], ['CONFIRMED', 'dismissed'])


class MatchLabels(unittest.TestCase):
    rows = [('cell', 'CELL', 'match'), ('lam', 'RADIATION', 'anode MoKa appears in .pdf but no clear powder-context radiation found'),
            ('f:aaa', 'intensity_type', 'the powder pattern intensities were visually estimated (per the .pdf), so Intensity Instr. should be Visual, not Gandolfi.'),
            ('f:bbb', 'analysis', "Analysis present but no 'average of N' stated — confirm it is an average, not a single point."),
            ('f:ccc', 'classification', 'docx has no Structure comment'), ('f:ddd', 'classification', 'docx names a group Mindat does not')]

    def test_cell_and_radiation_by_code(self):
        self.assertEqual(G._match_report_label('CELL: value match to a reported cell — 3/3 axes\n↳ matches the p', self.rows), 'cell')
        self.assertEqual(G._match_report_label('RADIATION: anode MoKa appears in .pdf but no clear powder-context radiation found', self.rows), 'lam')

    def test_prefix_and_reworded(self):
        # the exact 80-character prefix the GUI labelled it with
        msg = "Analysis present but no 'average of N' stated — confirm it is an average, not a single point."
        self.assertEqual(G._match_report_label('analysis: ' + msg[:80], self.rows), 'f:bbb')
        # a reworded finding of a code the entry raises once still takes the verdict
        self.assertEqual(G._match_report_label('intensity_type: the powder pattern intensities were visually estimated (per the .pdf), so Intens', self.rows), 'f:aaa')
        # two findings of one code and no prefix match: nobody gets it
        self.assertIsNone(G._match_report_label('classification: something else entirely', self.rows))
        self.assertIsNone(G._match_report_label('no colon here', self.rows))


if __name__ == '__main__':
    unittest.main()


class Idempotent(unittest.TestCase):
    def test_import_notes_are_replaced_not_stacked(self):
        n = 'my own note ‖ triage_report.txt decided on findings this version does not raise: [x] docx 3 dp  vs  pdf 2 dp ‖ triage_report.txt entry note: b'
        self.assertEqual(G._without_import_notes(n, 'triage_report.txt'), 'my own note')
        self.assertEqual(G._without_import_notes('', 'triage_report.txt'), '')


class UploadRoute(unittest.TestCase):
    """The Import triage button uploads the report; the route merges it as the CLI flag does."""
    def setUp(self):
        self.saved = {k: G.STATE.get(k) for k in ('docx', 'order', 'triage', 'out_dir')}
        G.STATE['docx'] = {'suenoite': '/nowhere/suenoite.docx'}
        G.STATE['order'] = ['suenoite']
        G.STATE['triage'] = {}
        self.patched = (G.C.entry_id, G.get_analysis, G._save_triage)
        G.C.entry_id = lambda p: 'I003638'
        G.get_analysis = lambda key: {'findings': []}      # truthy: an analysed entry
        G._entry_rows_orig = G._entry_rows
        G._entry_rows = lambda d: [('f:int', 'intensity_type', 'the powder pattern intensities were visually estimated'),
                                   ('cell', 'CELL', 'match')]      # the cell row carries the status word, as _entry_rows gives it
        G._save_triage = lambda: None

    def tearDown(self):
        G.C.entry_id, G.get_analysis, G._save_triage = self.patched
        G._entry_rows = G._entry_rows_orig
        for k, v in self.saved.items():
            G.STATE[k] = v

    def test_upload_merges_and_reports(self):
        import io
        with G.app.test_client() as c:
            r = c.post('/api/triage/import', data={'report': (io.BytesIO(REPORT.encode('utf-8')), 'icdd_report.txt')},
                       content_type='multipart/form-data')
        j = r.get_json()
        self.assertTrue(j['ok'], j)
        self.assertEqual(j['summary']['entries'], 1)               # petersite is not in this folder
        self.assertEqual(j['summary']['unknown_entries'], ['I002449'])
        self.assertEqual(j['summary']['matched'], 2)
        t = G.STATE['triage']['suenoite']
        self.assertEqual(t['findings']['f:int']['verdict'], 'confirm')
        self.assertEqual(t['findings']['f:int']['imported'], 'icdd_report.txt')
        self.assertEqual(t['findings']['cell']['verdict'], 'dismiss')
        self.assertEqual(t['accept'], 'agree')
        self.assertTrue(t['reviewed'])

    def test_the_path_form_takes_a_text_file_only(self):
        # the JSON {path} form names a file on the machine hosting the GUI: only a .txt report is
        # opened, so the endpoint cannot be used to probe for other files (audit 2026-09-10)
        # The assertion pins the GUARD's own message: with the guard gone the parser opens the file
        # and refuses it with a message that also says '.txt' (audit 2026-09-16).
        with G.app.test_client() as c:
            r = c.post('/api/triage/import', json={'path': '/etc/passwd'})
            self.assertEqual(r.status_code, 400)
            self.assertIn('a triage report is a .txt file', r.get_json()['error'])
            r = c.post('/api/triage/import', json={'path': '/no/such/dir/triage_report.txt'})
            self.assertEqual(r.status_code, 400)
            self.assertIn('no such file', r.get_json()['error'])

    def test_the_path_form_refuses_a_file_too_large_to_be_a_report(self):
        # a triage report is a few KB: a .txt over 8 MB is refused before it is opened
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            big = os.path.join(d, 'triage_report.txt')
            with open(big, 'wb') as fh:
                fh.seek(8 * 1024 * 1024)                    # 8 MB + 1 byte
                fh.write(b'\n')
            self.assertEqual(os.path.getsize(big), 8 * 1024 * 1024 + 1)
            with G.app.test_client() as c:
                r = c.post('/api/triage/import', json={'path': big})
                self.assertEqual(r.status_code, 400)
                self.assertIn('too large', r.get_json()['error'])

    def test_not_a_report_is_a_400(self):
        import io
        with G.app.test_client() as c:
            r = c.post('/api/triage/import', data={'report': (io.BytesIO(b'hello world'), 'notes.txt')},
                       content_type='multipart/form-data')
        self.assertEqual(r.status_code, 400)
        self.assertIn('not a triage report', r.get_json()['error'])


class WhatWasJudged(unittest.TestCase):
    """A CELL / RADIATION / per-parameter verdict lands only on a row that still says what was judged."""

    def test_a_cell_verdict_needs_the_same_status(self):
        label = 'CELL: value match to a reported cell — 3/3 axes, direct, Σ|Δ|=0.0000 Å\n↳ matches the p'
        self.assertEqual(G._match_report_label(label, [('cell', 'CELL', 'match')]), 'cell')
        self.assertIsNone(G._match_report_label(label, [('cell', 'CELL', 'investigate')]))
        label = 'CELL: no exact cell match — closest off by Σ|Δ|=0.0560 Å over 3 axes — INVESTIGATE'
        self.assertEqual(G._match_report_label(label, [('cell', 'CELL', 'investigate')]), 'cell')
        self.assertIsNone(G._match_report_label(label, [('cell', 'CELL', 'nocell')]))
        self.assertEqual(G._match_report_label('CELL: no .pdf paired — the cell cannot be validated', [('cell', 'CELL', 'nopdf')]), 'cell')

    def test_a_radiation_verdict_needs_the_same_kind_and_anode(self):
        verify = 'RADIATION: anode MoKa appears in .pdf but no clear powder-context radiation found'
        flag = [('lam', 'RADIATION', 'docx anode MoKa but .pdf POWDER radiation is CuKα')]
        self.assertIsNone(G._match_report_label(verify, flag))                        # a soft 'verify' is not the anode mismatch
        self.assertEqual(G._match_report_label('RADIATION: docx anode MoKa but the .pdf collected the powder pattern with CuKα', flag), 'lam')   # reworded
        self.assertIsNone(G._match_report_label('RADIATION: docx anode FeKa but .pdf POWDER radiation is CuKα (λ docx=1.9373 pdf=1.5418)', flag))  # another anode

    def test_a_parameter_verdict_needs_the_same_kind_of_issue(self):
        rows = [('param:a', 'CELL a', 'precision: docx 3 dp  vs  pdf 4 dp')]
        self.assertEqual(G._match_report_label('CELL a: precision: docx 3 dp  vs  pdf 4 dp', rows), 'param:a')
        self.assertEqual(G._match_report_label('CELL a: precision: docx 2 dp  vs  pdf 4 dp', rows), 'param:a')
        self.assertIsNone(G._match_report_label('CELL a: esd: docx (5)  vs  pdf (3)', rows))
        self.assertIsNone(G._match_report_label('CELL b: precision: docx 3 dp  vs  pdf 4 dp', rows))


class Merge(unittest.TestCase):
    """import_triage_text over one stubbed entry: which finding each report line reaches, and what a re-import leaves."""
    KEY = 'I012345(Testite)'
    M1 = 'Intensity Type is Peak but the paper describes an area detector'
    M2 = 'the strongest line d = 4.144 is not in the paper powder table'
    HEAD = 'PXRD review — triage report\n' + '=' * 78 + '\n\nTESTITE   (I012345)   [REVIEWED]\n' + '-' * 78 + '\n'

    def setUp(self):
        self.saved = {k: G.STATE.get(k) for k in ('docx', 'order', 'triage', 'out_dir', 'folder')}
        self.patched = (G.C.entry_id, G.get_analysis, G._save_triage, G._entry_rows)
        G.STATE.update(docx={self.KEY: '/nowhere/%s.docx' % self.KEY}, order=[self.KEY], triage={})
        G.C.entry_id = lambda p: 'I012345'
        G.get_analysis = lambda key, **k: {'name': 'Testite', 'eid': 'I012345', 'findings': []}
        G._save_triage = lambda: None
        self.rows([('cell', 'CELL', 'match'), ('f:int', 'intensity_type', self.M1), ('f:refl', 'refl_missing', self.M2)])

    def rows(self, rows):
        G._entry_rows = lambda d: rows

    def tearDown(self):
        G.C.entry_id, G.get_analysis, G._save_triage, G._entry_rows = self.patched
        G.STATE.update(self.saved)

    def findings(self):
        return G.STATE['triage'][self.KEY]['findings']

    def test_a_note_without_a_verdict_stays_with_its_own_finding(self):
        import shutil, tempfile
        tmp = tempfile.mkdtemp(prefix='triage_rt_')
        try:
            G.STATE.update(folder=tmp, out_dir=tmp)
            G.STATE['triage'] = {self.KEY: {'findings': {
                'f:int': {'verdict': 'confirm', 'label': 'intensity_type: ' + self.M1[:80], 'note': 'agreed, change to Integrated'},
                'f:refl': {'verdict': None, 'label': 'refl_missing: ' + self.M2[:80], 'note': 'the line is in Table 2'}}}}
            with open(G._export_report(), encoding='utf-8') as fh:           # the report the tool itself writes for these two
                text = fh.read()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertIn('  [?           ] refl_missing: ', text)
        b = G._parse_triage_report(text)[0]
        self.assertEqual([(v['verdict'], v['note']) for v in b['verdicts']], [('CONFIRMED', 'agreed, change to Integrated'), ('?', 'the line is in Table 2')])
        G.STATE['triage'] = {}
        G.import_triage_text(text, 'triage_report.txt')
        f = self.findings()
        self.assertEqual((f['f:int']['verdict'], f['f:int']['note']), ('confirm', 'agreed, change to Integrated'))
        self.assertEqual((f['f:refl'].get('verdict'), f['f:refl']['note']), (None, 'the line is in Table 2'))

    def test_a_note_on_a_finding_no_longer_raised_is_kept_on_the_entry(self):
        self.rows([('cell', 'CELL', 'match'), ('f:int', 'intensity_type', self.M1)])
        text = self.HEAD + '  [CONFIRMED   ] intensity_type: %s\n       note: agreed\n  [?           ] refl_missing: %s\n       note: the line is in Table 2\n' % (self.M1[:80], self.M2[:80])
        s = G.import_triage_text(text, 'r.txt')
        self.assertEqual(self.findings()['f:int']['note'], 'agreed')
        self.assertEqual(s['kept_as_note'], 1)
        self.assertIn('the line is in Table 2', G.STATE['triage'][self.KEY]['note'])

    def test_a_reimport_leaves_a_decision_made_since_alone(self):
        text = self.HEAD + '  [CONFIRMED   ] refl_missing: %s\n       note: MR- agreed\n' % self.M2[:80]
        G.import_triage_text(text, 'icdd_report.txt')
        self.assertEqual(self.findings()['f:refl']['verdict'], 'confirm')
        s = G.import_triage_text(text, 'icdd_report.txt')                    # untouched in between: replaced by itself
        self.assertEqual((s['matched'], s['kept_local']), (1, 0))
        rec = self.findings()['f:refl']                                      # the page changes the record in place: the tag stays on it
        rec['verdict'] = 'dismiss'; rec['note'] = 'the line is there'
        s = G.import_triage_text(text, 'icdd_report.txt')
        self.assertEqual((s['matched'], s['kept_local']), (0, 1))
        rec = self.findings()['f:refl']
        self.assertEqual((rec['verdict'], rec['note']), ('dismiss', 'the line is there'))
        self.assertNotIn('imported', rec)                                    # it is the local reviewer's record now
        rec['verdict'] = None                                                # … and a verdict cleared by hand is not set again either
        rec['imported'] = 'icdd_report.txt'; rec['imported_as'] = ['confirm', 'MR- agreed']
        G.import_triage_text(text, 'icdd_report.txt')
        self.assertIsNone(self.findings()['f:refl']['verdict'])

    def test_the_line_that_names_the_finding_takes_it_whatever_the_order(self):
        self.rows([('cell', 'CELL', 'match'), ('f:refl', 'refl_missing', self.M2)])
        text = self.HEAD + ('  [dismissed   ] refl_missing: weak line d = 1.502 (I = 2) is not in the paper powder table\n'
                            '  [CONFIRMED   ] refl_missing: %s\n' % self.M2[:80])
        s = G.import_triage_text(text, 'r.txt')
        self.assertEqual(self.findings()['f:refl']['verdict'], 'confirm')
        self.assertEqual((s['matched'], s['kept_as_note'], s['kept_local']), (1, 1, 0))
        self.assertIn('[dismissed] refl_missing: weak line d = 1.502', G.STATE['triage'][self.KEY]['note'])

    def test_two_lines_of_a_code_and_one_finding_that_neither_names_is_nobodys(self):
        self.rows([('cell', 'CELL', 'match'), ('f:refl', 'refl_missing', self.M2)])
        text = self.HEAD + ('  [dismissed   ] refl_missing: weak line d = 1.502 (I = 2) is not in the paper powder table\n'
                            '  [CONFIRMED   ] refl_missing: weak line d = 1.321 (I = 1) is not in the paper powder table\n')
        s = G.import_triage_text(text, 'r.txt')
        self.assertEqual(self.findings(), {})
        self.assertEqual(s['kept_as_note'], 2)
        text = self.HEAD + '  [dismissed   ] refl_missing: the strongest line, reworded\n'       # one line, one finding: the reworded message still lands
        G.import_triage_text(text, 'r2.txt')
        self.assertEqual(self.findings()['f:refl']['verdict'], 'dismiss')

    def test_a_dismissed_match_does_not_silence_an_investigate(self):
        self.rows([('cell', 'CELL', 'investigate'), ('lam', 'RADIATION', 'docx anode CuKa but .pdf POWDER radiation is MoKα')])
        text = self.HEAD + ('  [dismissed   ] CELL: value match to a reported cell — 3/3 axes, direct, Σ|Δ|=0.0000 Å\n↳ matches the p\n'
                            '  [dismissed   ] RADIATION: anode CuKa appears in .pdf but no clear powder-context radiation found\n')
        s = G.import_triage_text(text, 'r.txt')
        self.assertEqual(self.findings(), {})
        self.assertEqual((s['matched'], s['kept_as_note']), (0, 2))
