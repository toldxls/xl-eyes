"""An entry whose .pdf scan failed must not spin the background pass (0.5.6 follow-up).

The first fix for the cached zero-page scan (issue #3) left such an entry OUT of the cache so that
reopening it would retry. But the dashboard counts every un-cached entry as pending and re-kicks
an idle analysis pass every 30 s while anything is, and each pass re-ran the failed scan (a 40 s
worker timeout): one bad .pdf kept a worker busy for as long as the GUI was open, and the folder
never reached pending 0. The rule now: the failure is cached and flagged; the background pass is
served from the cache; only the OPEN (retry=True) runs the scan again.
"""
import unittest

from pxrd_review.gui import review_gui as G


class UnreadablePdf(unittest.TestCase):
    def run_with(self, results):
        """get_analysis over a fake entry whose _serialize returns `results` in turn -> the calls made."""
        calls = []
        saved = (G._serialize, G._fingerprint, G.STATE.get('docx'), G.STATE.get('cache'))
        it = iter(results)
        try:
            G._serialize = lambda key: calls.append(key) or next(it)
            G._fingerprint = lambda key: [1]
            G.STATE['docx'] = {'k': '/nowhere/k.docx'}; G.STATE['cache'] = {}
            yield calls
        finally:
            G._serialize, G._fingerprint, G.STATE['docx'], G.STATE['cache'] = saved

    def test_a_failed_scan_is_cached_flagged_and_retried_only_by_the_open(self):
        bad = {'pdf': {'unreadable': True, 'pages': 0}}
        for calls in self.run_with([bad, bad, {'pdf': {'pages': 3}}]):
            G.get_analysis('k')                              # the background pass: runs the scan once
            self.assertEqual(calls, ['k']); self.assertTrue(G.STATE['cache']['k']['unreadable'])
            G.get_analysis('k')                              # the next pass: served from the cache, no re-scan
            self.assertEqual(calls, ['k'])
            G.get_analysis('k', retry=True)                  # the open: tried again
            self.assertEqual(calls, ['k', 'k'])
            G.get_analysis('k', retry=True)                  # and again, since it still failed
            self.assertEqual(calls, ['k', 'k', 'k']); self.assertFalse(G.STATE['cache']['k']['unreadable'])
            G.get_analysis('k', retry=True)                  # readable now: the open is served from the cache too
            self.assertEqual(calls, ['k', 'k', 'k'])

    def test_the_row_carries_a_badge_for_it(self):
        s = {'fixes': 0, 'cell': {'status': 'notext'}, 'files': {'pdf': True}, 'parse_error': None, 'lam': None,
             'mindat': {}, 'synthetic': False, 'findings': [], 'params': [], 'preview': {'severe': False, 'clean': False},
             'pdf': {'unreadable': True, 'pages': 0}}
        self.assertIn('.pdf unreadable', [b['label'] for b in G._badges(s)])
        s['pdf'] = {'pages': 3}
        self.assertNotIn('.pdf unreadable', [b['label'] for b in G._badges(s)])


class FailedTextRead(unittest.TestCase):
    """A text read that crashed or stalled gives the analysis '' — the same as a scanned paper. It is marked, so the
    entry is flagged unreadable (and retried on the open) instead of cached as 'no text layer'."""

    def test_the_reader_marks_a_failed_read_and_clears_it_on_a_good_one(self):
        saved = G.PW.run
        try:
            G.PW.run = lambda fn, *a, default=None, **k: default
            self.assertEqual(G._worker_pdf_reader('/nowhere/p.pdf'), '')
            self.assertIn('/nowhere/p.pdf', G._PDF_READ_FAILED)
            G.PW.run = lambda fn, *a, default=None, **k: ''              # a paper with no text layer: read, and empty
            self.assertEqual(G._worker_pdf_reader('/nowhere/p.pdf'), '')
            self.assertNotIn('/nowhere/p.pdf', G._PDF_READ_FAILED)
        finally:
            G.PW.run = saved; G._PDF_READ_FAILED.discard('/nowhere/p.pdf')

    def test_an_entry_whose_text_read_failed_is_unreadable_though_its_pages_were_counted(self):
        import os, shutil, tempfile
        import pymupdf
        from docx import Document
        from unittest import mock
        tmp = tempfile.mkdtemp(prefix='gui_cache_')
        saved = {k: G.STATE.get(k) for k in ('folder', 'out_dir', 'docx', 'order', 'pdf', 'cif', 'dft', 'cache')}
        try:
            pdf = os.path.join(tmp, 'I012345_Testite.pdf')
            doc = pymupdf.open(); doc.new_page().insert_text((72, 72), 'Testite: a = 5.6751(5), b = 7.1234(6), c = 9.8765(8) A.'); doc.save(pdf); doc.close()
            d = Document(); tb = d.add_table(rows=1, cols=9)
            for i, v in enumerate(["Author's Cell", '5.6751(5)', '7.1234(6)', '9.8765(8)', '', '', '', 'Pnma', '4']):
                tb.rows[0].cells[i].text = v
            docx = os.path.join(tmp, 'I012345(Testite).docx'); d.save(docx)
            G.STATE.update(folder=tmp, out_dir=os.path.join(tmp, 'review_out'), docx={'k': docx}, order=['k'],
                           pdf={'I012345': pdf}, cif={}, dft={}, cache={})
            real = G.PW.run
            with mock.patch.object(G.PW, 'run', lambda fn, *a, default=None, **k: default if fn is G.PW.text else real(fn, *a, default=default, **k)):
                out = G._serialize('k')
            self.assertEqual(out['pdf']['pages'], 1)
            self.assertTrue(out['pdf'].get('unreadable'))
            out = G._serialize('k')                                      # read properly: nothing left of the mark
            self.assertFalse(out['pdf'].get('unreadable'))
        finally:
            G.STATE.update(saved); G.PW.shutdown(); G._PDF_READ_FAILED.clear()
            shutil.rmtree(tmp, ignore_errors=True)


class CodeFingerprint(unittest.TestCase):
    """The cached analyses are computed through the whole package: a change to any module or data file of it
    retires them, not only a change to the modules the GUI imports by name."""

    def test_a_change_to_a_reader_or_a_data_file_moves_the_fingerprint(self):
        import os
        from unittest import mock
        from pxrd_review import paper_extract as PE, lattice
        base = G._code_fingerprint()
        self.assertEqual(G._code_fingerprint(), base)
        real = os.path.getmtime
        data = os.path.join(os.path.dirname(PE.__file__), 'data', 'gd_constants.json')
        for moved in (PE.__file__, lattice.__file__, data, G.X.__file__):
            with mock.patch.object(os.path, 'getmtime', lambda f, moved=moved: real(f) + (60 if os.path.abspath(f) == os.path.abspath(moved) else 0)):
                self.assertNotEqual(G._code_fingerprint(), base, os.path.basename(moved))


if __name__ == '__main__':
    unittest.main()
