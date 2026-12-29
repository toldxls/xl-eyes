"""The corpus dev scripts under tools/ — the parts that decide what a run REPORTS: which papers are in
it, what counts as caught, what may feed a shipped data file. Synthetic records only; no paper is read.

    python3 -m unittest tests.test_dev_tools -v
"""
import collections, contextlib, io, json, os, shutil, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import paper_features as PF
import corpus_paper_extract as CPE
import corpus_spectra as CS
import seed_faults as SF
import seed_spectra as SS
import hint_oracle as HO


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='devtools_')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class ErroredPaper(Tmp):
    """A paper on which the check raises stays in the run."""
    FULL = {k: True for k in PF.HAS_KEYS}

    def _fields(self, **st):
        f = {k: {'status': 'none', 'detail': '', 'value': None} for k in CPE.READERS}
        for k, v in st.items():
            f[k]['status'] = v
        return f

    def _ok(self, base):
        rec = {'fields': self._fields(coords='agrees', epma='agrees'), 'composition': 'ok', 'has': self.FULL}
        return {'base': base, 'record': rec, 'readers': [('coords', 'agrees'), ('epma', 'agrees')], 'stats': {'pdfs': 1}, 'lines': ['==== %s' % base], 'rows': [], 'failures': []}

    def test_the_worker_keeps_what_the_paper_prints(self):
        with mock.patch.object(CPE.PE, 'check_paper', side_effect=KeyError('site')), \
                mock.patch.object(CPE.PF, 'raw_text', return_value='x'), mock.patch.object(CPE.PF, 'features', return_value=self.FULL):
            pay = CPE._run_one(('/nowhere/b.pdf', None, 'b.pdf'))
        self.assertIn('fail', pay)
        self.assertEqual({v['status'] for v in pay['record']['fields'].values()}, {'error'})
        self.assertEqual(set(pay['record']['fields']), set(CPE.READERS))
        self.assertEqual(pay['record']['composition'], 'error'); self.assertIn('KeyError', pay['record']['error'])
        self.assertTrue(PF.is_target(pay['record']['has']))                       # still in the gauntlet's denominator

    def test_a_run_with_an_errored_paper(self):
        base = {n: {'fields': self._fields(coords='agrees', epma='agrees'), 'composition': 'ok', 'has': self.FULL} for n in ('a.pdf', 'b.pdf')}
        bpath = os.path.join(self.tmp, 'base.json')
        with open(bpath, 'w', encoding='utf-8') as f:
            json.dump(base, f)
        pays = {'a.pdf': self._ok('a.pdf'), 'b.pdf': {'base': 'b.pdf', 'fail': "'site'", 'record': CPE.error_record("KeyError: 'site'", self.FULL)}}
        out = io.StringIO()
        with mock.patch.object(CPE, '_jobs', return_value=[('/nowhere/a.pdf', None, 'a.pdf'), ('/nowhere/b.pdf', None, 'b.pdf')]), \
                mock.patch.object(CPE, '_run_one', side_effect=lambda j: pays[j[2]]), contextlib.redirect_stdout(out):
            CPE.main(['x'], ['x'], self.tmp, 't', baseline=bpath, n_jobs=1)
        out = out.getvalue()
        self.assertIn('ERRORS 1 papers', out); self.assertIn('b.pdf', out.split('ERRORS 1 papers')[1].split('\n')[1])
        with open(os.path.join(self.tmp, 'paper_checks_paperst.json'), encoding='utf-8') as f:
            papers = json.load(f)
        self.assertEqual(papers['b.pdf']['fields']['coords']['status'], 'error')   # in the record: the next run's baseline knows it
        diff = out[out.index('DIFF vs baseline'):]
        self.assertIn('2 papers in both', diff); self.assertNotIn('no status changed', diff)
        self.assertTrue(any(l.split()[:4] == ['coords', 'agrees', '->', 'error'] and 'b.pdf' in l for l in diff.split('\n')), diff)
        self.assertTrue(any(l.split()[:4] == ['composition', 'ok', '->', 'error'] for l in diff.split('\n')), diff)
        first = lambda part, key: next(l for l in part.split('\n') if l.split()[:1] == [key])
        coords = first(out[out.index('GAUNTLET'):], 'coords')
        self.assertIn('1  50 %', coords); self.assertIn('error 1', coords); self.assertIn('b.pdf', coords)   # one of two verified: the rate does not rise
        self.assertIn('1 of    2  50 %  error 1', first(out[out.index('WHOLE CORPUS'):], 'coords'))
        self.assertEqual(first(out[out.index('READERS ('):], 'coords').split()[1:4], ['2', '1', '1'])     # read 2, verified 1, agree 1

    def test_no_error_is_said_too(self):
        out = io.StringIO()
        with mock.patch.object(CPE, '_jobs', return_value=[('/nowhere/a.pdf', None, 'a.pdf')]), \
                mock.patch.object(CPE, '_run_one', side_effect=lambda j: self._ok(j[2])), contextlib.redirect_stdout(out):
            CPE.main(['x'], ['x'], self.tmp, '', n_jobs=1)
        self.assertIn('ERRORS 0 papers on which the check raised\n', out.getvalue())

    def test_diff_names_what_the_run_left_out(self):
        rec = {'fields': self._fields(coords='agrees'), 'composition': 'ok'}
        lines = CPE.diff({'a.pdf': rec, 'gone.pdf': rec}, {'a.pdf': rec})
        self.assertIn('  no status changed', lines)
        self.assertTrue(any('1 baseline papers are not in this run' in l and 'gone.pdf' in l for l in lines))
        self.assertFalse(any('not in this run' in l for l in CPE.diff({'a.pdf': rec}, {'a.pdf': rec})))


class PaperLists(Tmp):
    def test_a_file_is_one_name_per_line(self):
        p = os.path.join(self.tmp, 'list.txt')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('100_I000001.pdf\n200 testite I000002.pdf\n\n  300_I000003.pdf  \n')
        self.assertEqual(CPE.subset_of(p), {'100_I000001.pdf', '200 testite I000002.pdf', '300_I000003.pdf'})

    def test_a_command_line_value_is_a_comma_list(self):
        self.assertEqual(CPE.subset_of('a b.pdf, c.pdf,'), {'a b.pdf', 'c.pdf'})

    def test_a_listed_name_that_is_not_run_is_said(self):
        err = io.StringIO()
        jobs = [('/x/a b.pdf', None, 'a b.pdf')]
        self.assertEqual(CPE.not_run({'a b.pdf', 'nowhere.pdf'}, jobs, err=err), ['nowhere.pdf'])
        self.assertIn('1 of 2 listed names are NOT run', err.getvalue()); self.assertIn('  nowhere.pdf\n', err.getvalue())
        err = io.StringIO()
        self.assertEqual(CPE.not_run({'a b.pdf'}, jobs, err=err), []); self.assertEqual(err.getvalue(), '')
        self.assertEqual(CPE.not_run(None, jobs, err=err), [])                    # no list: nothing to miss
        self.assertEqual(CPE.not_run({'nowhere.pdf'}, jobs, limit=1, err=err), [])   # a smoke run stops early by design

    def test_the_walk_takes_a_name_with_a_space(self):
        d = os.path.join(self.tmp, 'papers'); os.makedirs(d)
        for n in ('200 testite I000002.pdf', '100_I000001.pdf', '400_I000004.pdf'):
            open(os.path.join(d, n), 'wb').close()
        p = os.path.join(self.tmp, 'list.txt')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('100_I000001.pdf\n200 testite I000002.pdf\n')
        self.assertEqual(sorted(j[2] for j in CPE._jobs([d], subset=CPE.subset_of(p))), ['100_I000001.pdf', '200 testite I000002.pdf'])


class OutputFolder(unittest.TestCase):
    def test_given_else_the_environment_else_refused(self):
        with mock.patch.dict(os.environ, {'PXRD_CORPUS_OUT': '/somewhere/out'}):
            self.assertEqual(CPE.out_dir_of('/given'), '/given')
            self.assertEqual(CPE.out_dir_of(None), '/somewhere/out')
        env = {k: v for k, v in os.environ.items() if k != 'PXRD_CORPUS_OUT'}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(SystemExit) as cm:
                CPE.out_dir_of(None)
            self.assertIn('PXRD_CORPUS_OUT', str(cm.exception))

    def test_no_tool_carries_a_folder_of_its_own(self):
        tools = os.path.dirname(os.path.abspath(CPE.__file__))
        for n in sorted(os.listdir(tools)):
            if n.endswith('.py'):
                with open(os.path.join(tools, n), encoding='utf-8') as f:
                    self.assertNotRegex(f.read(), r"default=['\"](?:/Users/|/home/|[A-Za-z]:\\)", n)


class WindowsFeed(Tmp):
    """What may feed the shipped band windows."""
    def test_a_named_form_of_unpublished_work_is_kept_out(self):
        for p in ('/data/proposals 2031/x.pdf', '/data/M1234/x.pdf', '/data/M1234 notes/sub/x.pdf', '/data/m1234/x.pdf',
                  '/data/review_out/x.pdf', 'M1234/x.pdf'):
            ok, why = CS.feeds_windows(p)
            self.assertFalse(ok, p); self.assertIn('unpublished', why)
        for p in ('/data/Journal papers/x.pdf', '/data/Part 1/Files/M1234.pdf', '/data/MTG_2031/x.pdf', '/data/M12345/x.pdf'):
            self.assertEqual(CS.feeds_windows(p), (True, ''), p)                  # a FOLDER named by a four-digit memo number, nothing wider

    def test_a_folder_the_keeper_names_privately_is_kept_out(self):
        # the names of private folders are in no public file: they come from a git-ignored list or the environment
        saved = CS.EXCLUDE
        try:
            CS.EXCLUDE = CS._exclude(['Committee Work'])
            self.assertFalse(CS.feeds_windows('/data/committee work/2031/x.pdf')[0])
            self.assertEqual(CS.feeds_windows('/data/Journal papers/x.pdf'), (True, ''))
            CS.EXCLUDE = CS._exclude(['MS', 'Work'])
            self.assertEqual(CS.feeds_windows('/data/forms and items/x.pdf'), (True, ''))      # letters inside another word are not the folder's name
            self.assertFalse(CS.feeds_windows('/data/MS/x.pdf')[0]); self.assertFalse(CS.feeds_windows('/data/Work 2031/sub/x.pdf')[0])
            self.assertEqual(CS.feeds_windows('/data/Homework/x.pdf'), (True, ''))
        finally:
            CS.EXCLUDE = saved
        os.environ['PXRD_PRIVATE_NAMES'] = 'Alpha, Beta Folder'
        try:
            self.assertTrue({'Alpha', 'Beta Folder'} <= set(CS.private_names()))
        finally:
            del os.environ['PXRD_PRIVATE_NAMES']
        # the list file: a byte-order mark, a comment after a name and blank lines are not names
        saved_file = CS.PRIVATE_NAMES_FILE
        try:
            CS.PRIVATE_NAMES_FILE = os.path.join(self.tmp, 'names')
            with open(CS.PRIVATE_NAMES_FILE, 'w', encoding='utf-8') as f:
                f.write('\ufeffSecret Work\n\n# a comment\nOther  # why\n')
            self.assertTrue({'Secret Work', 'Other'} <= set(CS.private_names()))
            self.assertFalse(any('#' in n or n.startswith('\ufeff') for n in CS.private_names()))
        finally:
            CS.PRIVATE_NAMES_FILE = saved_file

    def test_only_a_folder_named_as_published_feeds(self):
        pub = os.path.join(self.tmp, 'published'); other = os.path.join(self.tmp, 'new folder')
        roots = CS.published_roots(pub)
        self.assertEqual(CS.feeds_windows(os.path.join(pub, 'a', 'x.pdf'), roots), (True, ''))
        ok, why = CS.feeds_windows(os.path.join(other, 'x.pdf'), roots)           # a private folder in a form no name filter knows
        self.assertFalse(ok); self.assertIn('outside the folders named as published', why)
        self.assertFalse(CS.feeds_windows(os.path.join(pub + ' drafts', 'x.pdf'), roots)[0])     # a sibling that only shares the prefix
        self.assertFalse(CS.feeds_windows(os.path.join(pub, 'M1234', 'x.pdf'), roots)[0])       # named as published, and still a memo folder
        self.assertEqual(CS.feeds_windows(os.path.join(other, 'x.pdf')), (True, ''))            # no folder named: the name filter alone (reading only)

    def test_the_roots_come_from_the_argument_or_the_environment(self):
        with mock.patch.dict(os.environ, {'PXRD_PUBLISHED_DIRS': '/pub/a, /pub/b'}):
            self.assertEqual(CS.published_roots(None), [os.path.realpath('/pub/a'), os.path.realpath('/pub/b')])
            self.assertEqual(CS.published_roots('/pub/c'), [os.path.realpath('/pub/c')])
        env = {k: v for k, v in os.environ.items() if k != 'PXRD_PUBLISHED_DIRS'}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertIsNone(CS.published_roots(None)); self.assertIsNone(CS.published_roots(' , '))

    def test_a_build_with_no_published_folder_writes_nothing(self):
        with mock.patch.object(CS.CPE, '_jobs', side_effect=AssertionError('nothing is to be read')), mock.patch('builtins.open', side_effect=AssertionError('nothing is to be written')):
            with self.assertRaises(SystemExit) as cm:
                CS.main([self.tmp], self.tmp, '', build=True)
        self.assertIn('--published', str(cm.exception))

    def test_the_report_says_what_fed_and_what_did_not(self):
        fed = collections.Counter({('corpus/Journal papers', ''): 40, ('corpus/M1234', "a path of unpublished work or of the tool's own output ('M1234')"): 7,
                                   ('corpus/new folder', 'outside the folders named as published'): 3})
        L = CS.fed_lines(fed, ['/corpus/Journal papers'])
        self.assertIn('folders named as published: /corpus/Journal papers', L[1])
        self.assertTrue(any('corpus/M1234' in l and 'KEPT OUT' in l and ' 7 ' in l for l in L))
        self.assertTrue(any('corpus/new folder' in l and 'KEPT OUT: outside' in l for l in L))
        self.assertTrue(any('corpus/Journal papers' in l and 'feeds the windows' in l for l in L))
        self.assertEqual(L[-1].strip(), 'fed by 40 papers; 10 kept out')
        self.assertIn('NO folder is named as published', CS.fed_lines(fed, None)[1])

    def test_a_paper_is_counted_under_its_first_folder(self):
        root = os.path.join(self.tmp, 'corpus')
        self.assertEqual(CS._folder_of(os.path.join(root, 'M1234', 'sub', 'x.pdf'), [root]), os.path.join('corpus', 'M1234'))
        self.assertEqual(CS._folder_of(os.path.join(root, 'x.pdf'), [root]), 'corpus')


class SeededBasis(unittest.TestCase):
    SENT = 'The empirical formula of testite, calculated on the basis of %s O apfu, is Al1.80Fe0.10Cr0.10O3.'

    def _paper(self, sent):
        text = 'Testite, a new mineral. Chemical composition. Electron microprobe analyses (wt%) are given in Table 1. ' + sent + ' The mineral is orthorhombic.'
        b, bs = SF.PE.basis_statement(text)
        return {'name': 'testite', 'basis': b, 'basis_sentence': bs}, text

    def test_the_sentence_states_the_seeded_basis(self):
        ex, text = self._paper(self.SENT % '3')
        self.assertEqual(ex['basis'], ('O', 3.0))
        for kind, new in (('+1', 4.0), ('-1', 2.0), ('x2', 6.0)):
            hurt, what, text2 = SF._seed_basis(ex, kind, text)
            self.assertEqual(hurt['basis'], ('O', new)); self.assertEqual(what, 'O 3 -> %g' % new)
            self.assertIn('on the basis of %g O apfu' % new, hurt['basis_sentence'])   # what the check holds the basis against
            self.assertNotIn('basis of 3 O', hurt['basis_sentence']); self.assertNotIn('basis of 3 O', text2)
            self.assertIn('Al1.80Fe0.10Cr0.10O3', text2)                           # the formula's own subscript is not the basis
            self.assertEqual(SF.PE.basis_statement(text2), (hurt['basis'], hurt['basis_sentence']))   # … and it is what the reader reads
        self.assertEqual(ex['basis'], ('O', 3.0)); self.assertIn('basis of 3 O', ex['basis_sentence'])   # the paper's own record is untouched

    def test_a_basis_that_cannot_be_restated_is_not_seeded(self):
        ex, text = self._paper(self.SENT % '3')
        self.assertEqual(SF._seed_basis(dict(ex, basis_sentence='a sentence the text does not hold, 3 O'), '+1', text), (None, None, None))
        self.assertEqual(SF._seed_basis(dict(ex, basis_sentence=''), '+1', text), (None, None, None))
        self.assertEqual(SF._seed_basis(dict(ex, basis=('O', 1.0)), '-1', text), (None, None, None))          # 0 O is no basis
        self.assertEqual(SF._seed_basis(dict(ex, basis=('element', 'Si', 2.0)), '+1', text), (None, None, None))
        self.assertEqual(SF._seed_basis(dict(ex, basis=('O', 12.0)), '+1', text), (None, None, None))         # the sentence carries no 12 of its own


class SeededPowder(unittest.TestCase):
    WIDE = 'the table follows no cell the paper gives (best of 2 tried) — the cell, the indexing, or the reading of the table is off [unverified]'
    MANY = '4 lines do not follow the cell (up to 8.0 % off) — the indexing, the cell or the reading of the table is off; a paper slips once or twice, not 4 times [unverified]'

    def test_a_line_that_was_there_before_is_not_the_faults(self):
        hkl = (1, 0, 0)
        for wide in (self.WIDE, self.MANY):
            cc = {'status': 'checked', 'bad': [], 'lines': ['powder: 10 lines', wide]}
            self.assertEqual(SF._verdict_powder(cc, hkl, {'powder: 10 lines', wide}), 'missed')
            self.assertEqual(SF._verdict_powder(cc, hkl, {'powder: 10 lines'}), 'noted')            # the fault brought the doubt
        named = '5.1230 (1 0 0) sits 1.2 % off the cell'
        cc = {'status': 'checked', 'bad': [], 'lines': [self.WIDE, named]}
        self.assertEqual(SF._verdict_powder(cc, hkl, {self.WIDE}), 'noted')                         # a new line names the seeded reflection
        self.assertEqual(SF._verdict_powder(cc, hkl, {self.WIDE, named}), 'missed')
        self.assertEqual(SF._verdict_powder({'status': 'checked', 'bad': [(5.2, 100, (1, 0, 0), 5.1, 0.02)], 'lines': [self.WIDE]}, hkl, {self.WIDE}), 'caught')
        self.assertEqual(SF._verdict_powder({'status': 'nocell', 'lines': []}, hkl, set()), 'noted')

    def test_a_table_doubted_as_published_is_not_seeded(self):
        self.assertTrue(SF._table_doubted({'status': 'checked', 'bad': [], 'lines': [self.WIDE]}))
        self.assertTrue(SF._table_doubted({'status': 'checked', 'bad': [], 'lines': [self.MANY]}))
        self.assertFalse(SF._table_doubted({'status': 'checked', 'bad': [], 'lines': ['powder: 10 of 10 lines follow the cell']}))
        self.assertFalse(SF._table_doubted(None))


class SeededSpectra(unittest.TestCase):
    """A sentence with a pair the paper prints off beside one that reproduces: the first is flagged at
    every size seeded into the second, and is not the fault's."""
    def _claims(self, _text, split):
        _raw, sents = split
        C = SS.S.Claim
        out = []
        for s in sents:
            out.append({'claim': C('lib_oo', 2.95, '2.95', 2, 3400.0, None, 'list', s), 'status': 'off', 'grade': 'flag', 'calc': 2.79})
            good = '2.66 Å (3028' in s                                                               # the stand-in check: this pair reproduces as printed, and any change to it is noticed
            out.append({'claim': C('lib_oo', 2.66, '2.66' if good else 'x', 2, 3028.0, None, 'list', s), 'status': 'reproduced' if good else 'off', 'grade': None if good else 'info', 'calc': 2.66})
        return out

    def test_only_what_the_fault_adds_is_scored(self):
        raw = sents = ['Three distances follow from Libowitzky (1999): 2.66 Å (3028 cm-1) and 2.95 Å (3400 cm-1).']
        with mock.patch.object(SS.S, 'check_claims', side_effect=self._claims):
            before = SS.graded(raw, sents, 0)
            self.assertIn(('lib_oo', '2.95', 3400.0, 'flag'), before)
            self.assertEqual(SS.outcome(raw, sents, 0, before), 'MISSED')                             # the paper as printed: the fault added nothing
            self.assertEqual(SS.outcome(raw, sents, 0), 'CAUGHT')                                    # … which is what scoring every line would call it
            hurt = [sents[0].replace('2.66', '2.68')]
            self.assertEqual(SS.outcome(raw, hurt, 0, SS.graded(raw, sents, 0)), 'NOTED')             # the seeded pair's own line, not the other pair's flag

    def test_a_paper_is_seeded_against_itself(self):
        t = 'Three distances follow from Libowitzky (1999): 2.66 Å (3028 cm-1) and 2.95 Å (3400 cm-1).'
        with mock.patch.object(SS.S, 'check_claims', side_effect=self._claims), mock.patch.object(SS.S, 'split', return_value=([t], [t])), \
                mock.patch.object(SS.PE, 'text_of', return_value=t):
            rows = SS.seed_paper('/nowhere/x.pdf')
        got = collections.Counter(r[4] for r in rows)
        self.assertEqual(len(rows), 16); self.assertEqual(set(got), {'NOTED'}, got)                  # the standing flag is never counted for a fault


class HintOracle(unittest.TestCase):
    def _rec(self, before, after, content='c1'):
        f = lambda code, msg, anchor=None, sev='flag': {'code': code, 'sev': sev, 'msg': msg, 'anchor': anchor}
        return {'docx': 'x.docx', 'content': content, 'changed': [{'row': 3, 'col': 1, 'label': 'Primary Reference', 'before': 'b', 'after': 'a'}],
                'before': [f(*x) for x in before], 'after': [f(*x) for x in after]}

    def test_a_reworded_flag_still_stands(self):
        b = ("ref_title_case", "the title is in Title Case; sentence case: 'A new mineral from the Test mine, Utah'", 'reference')
        a = ("ref_title_case", "the title is in Title Case; sentence case: 'A new mineral from the Test mine, Utah, USA'", 'reference')
        per, _other, persist = HO.score([self._rec([b], [a])])
        self.assertEqual(dict(per['ref_title_case']), {'flags': 1, 'persists': 1, 'changed': 1})
        self.assertTrue(persist['ref_title_case'][0][1].startswith('(reworded on AFTER) '))
        per, _o, _p = HO.score([self._rec([b], [b])])
        self.assertEqual(dict(per['ref_title_case']), {'flags': 1, 'persists': 1})
        per, _o, _p = HO.score([self._rec([b], [])])
        self.assertEqual(dict(per['ref_title_case']), {'flags': 1, 'resolved': 1})

    def test_each_flag_on_after_answers_for_one_before(self):
        b1 = ('precision', "a = 5.12 is written without its esd", 'a'); b2 = ('precision', "c = 7.3 is written without its esd", 'c')
        self.assertEqual(HO.still_flagged([dict(zip(('code', 'msg', 'anchor', 'sev'), x + ('flag',))) for x in (b1, b2)],
                                          [{'code': 'precision', 'msg': "c = 7.31 is written without its esd", 'anchor': 'c', 'sev': 'flag'}]), [None, 'changed'])
        per, _o, _p = HO.score([self._rec([b1, b1], [b1])])                        # two of a kind before, one after: one went
        self.assertEqual(dict(per['precision']), {'flags': 2, 'persists': 1, 'resolved': 1})
        per, _o, _p = HO.score([self._rec([b1], [('precision', 'a = 5.123 is written without its esd', 'a', 'note')])])
        self.assertEqual(dict(per['precision']), {'flags': 1, 'resolved': 1})      # a note is not a flag still standing
        per, _o, _p = HO.score([self._rec([b1], [('other_code', 'a = 5.123 …', 'a')])])
        self.assertEqual(dict(per['precision']), {'flags': 1, 'resolved': 1})

    def test_the_report_has_the_column(self):
        b = ("ref_title_case", "sentence case: 'A new mineral'", 'reference'); a = ("ref_title_case", "sentence case: 'A new mineral, USA'", 'reference')
        txt = HO.report([self._rec([b], [a])], [], [], '', 1)
        head = next(l for l in txt.split('\n') if l.split()[:1] == ['code']); row = next(l for l in txt.split('\n') if l.split()[:1] == ['ref_title_case'])
        self.assertEqual(head.split()[:5], ['code', 'flags', 'resolved', 'persists', 'changed'])
        self.assertEqual(row.split()[:5], ['ref_title_case', '1', '0%', '1', '1'])


if __name__ == '__main__':
    unittest.main()
