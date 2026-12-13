"""The entry writer end to end, on synthetic folders: `annotate_review.main()` run over an invented batch in a temp
directory. What must hold whatever the checks find — the source docx is never touched, a flagged entry is written as
`<name>_edited.docx` and a clean one under its own name, a rerun adds nothing, the strip takes the tool's own marks and
nobody else's, a person's Accept / Reject decision stands (typed with Track Changes on or off), and the one tracked fix
is case-only, written once, and never doubled.

The checks themselves are stubbed (`extra_checks.run_all`) and the .pdf is a text file read through the reader hook, so
the cases pin the WRITER and do not move when a check does."""
import contextlib
import hashlib
import io
import os
import re
import shutil
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

from docx import Document

from pxrd_review import annotate_review as A
from pxrd_review import cell_lambda_check as C
from pxrd_review import extra_checks as X
from pxrd_review import mindat

CELL = ('9.123(2)', '7.456(1)', '12.345(3)', '90', '101.23(1)', '90', 'P121/c1', '4')
SHORT = ('9.12',) + CELL[1:]                    # a typed to two decimals: a significant-figures flag on the cell
PAPER = ('Powder X-ray diffraction data were collected with CuKa radiation. The unit-cell parameters refined from the '
         'powder data are a = 9.123(2), b = 7.456(1), c = 12.345(3) A, beta = 101.23(1), V = 823.4(3) A3 and Z = 4.')
REF = 'Testite, a New Phosphate Mineral Isotypic with Otherite. Author, A. B. Am. Mineral.. 2025. 110(7) 1105-1111.'
FIX = 'Testite, a new phosphate mineral isotypic with otherite. Author, A. B. Am. Mineral.. 2025. 110(7) 1105-1111.'
HUMAN = 'A. Reviewer'


def make_entry(path, cell=CELL, anode='CuKa', lam='1.5418', ref=None, name='Testite'):
    """A minimal entry docx: the Accept / Reject / Replace boxes, the name, the cell rows, the radiation row and,
    optionally, a Primary Reference."""
    doc = Document()
    t = doc.add_table(rows=1, cols=6)
    for c, v in zip(t.rows[0].cells, ['Accept', '', 'Reject', '', 'Replace', '']):
        c.text = v
    t = doc.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = 'Mineral'; t.rows[0].cells[1].text = name
    t = doc.add_table(rows=2, cols=11)
    for c, v in zip(t.rows[0].cells, ["Author's Cell"] + list(cell) + ['', '']):
        c.text = v
    for c, v in zip(t.rows[1].cells, ['Crystal Cell'] + list(cell) + ['', '']):
        c.text = v
    t = doc.add_table(rows=1, cols=5)
    for c, v in zip(t.rows[0].cells, ['Radiation = ', anode, 'l = ', lam, '']):
        c.text = v
    if ref:
        t = doc.add_table(rows=2, cols=2)
        t.rows[0].cells[0].text = 'References'
        t.rows[1].cells[0].text = 'Primary Reference'; t.rows[1].cells[1].text = ref
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc.save(path)
    return path


def make_paper(path, text=PAPER):
    """The 'paper': a text file named .pdf, read through `cell_lambda_check.set_pdf_reader`."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    return path


def _read_paper(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha1(f.read()).hexdigest()


def part(path, name='word/document.xml'):
    with zipfile.ZipFile(path) as z:
        return z.read(name).decode('utf-8') if name in z.namelist() else ''


def patch_xml(path, fn):
    """Edit word/document.xml as text — a reviewer's change, made outside python-docx."""
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    new = fn(parts['word/document.xml'].decode('utf-8'))
    assert new != parts['word/document.xml'].decode('utf-8'), 'the edit changed nothing'
    parts['word/document.xml'] = new.encode('utf-8')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zo:
        for n, d in parts.items():
            zo.writestr(n, d)
    with open(path, 'wb') as f:
        f.write(buf.getvalue())


def tool_comments(path):
    return re.findall(r'<w:comment [^>]*w:author="%s"' % re.escape(A.AUTHOR), part(path, 'word/comments.xml'))


def boxes(path):
    cells = Document(path).tables[0].rows[0].cells
    return {cells[i].text: A._cell_text(cells[i + 1]) for i in (0, 2, 4)}


def ref_cell(path):
    """(visible text, struck-out text, [(ins|del, author)]) of the Primary Reference value cell."""
    doc = Document(path)
    tc = [r.cells[1] for t in doc.tables for r in t.rows if r.cells[0].text.strip() == 'Primary Reference'][0]._tc
    return (''.join(t.text or '' for t in tc.iter(A._q('t'))),
            ''.join(t.text or '' for t in tc.iter(A._q('delText'))),
            [(e.tag.split('}')[1], e.get(A._q('author'))) for e in tc.iter() if e.tag in (A._q('ins'), A._q('del'))])


class Folder(unittest.TestCase):
    """A temp batch: Files/ holds the entries and their papers, review_out/ is the default output."""
    findings = ()                                   # what the stubbed checks return for every entry

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix='pxrd_writer_'))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(C.set_pdf_reader, C._pdf_reader)                 # whatever reader was installed (the GUI installs its own) goes back
        C.set_pdf_reader(_read_paper)
        for target, name, repl in ((mindat, 'refresh_struct_if_stale', lambda *a, **k: None),
                                   (mindat, 'print_cache_banner', lambda *a, **k: None),
                                   (X, 'run_all', lambda *a, **k: self.check(*a, **k))):
            p = mock.patch.object(target, name, repl)
            p.start(); self.addCleanup(p.stop)

    def check(self, entry, *a, **k):
        """Stands in for the checks: the same findings for every entry."""
        return list(self.findings)

    def entry(self, eid='I999001', name='Testite', sub='Files', paper=PAPER, **kw):
        dp = make_entry(os.path.join(self.root, sub, '%s(%s).docx' % (eid, name)), name=name, **kw)
        if paper:
            make_paper(os.path.join(self.root, sub, eid + '.pdf'), paper)
        return dp

    def run_tool(self, *argv, folder=None):
        """annotate_review.main() over the batch -> (console text, SystemExit message or None)."""
        out, stop = io.StringIO(), None
        with mock.patch.object(sys, 'argv', ['annotate_review', folder or self.root, '--no-logs'] + list(argv)):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                try:
                    A.main()
                except SystemExit as e:
                    stop = str(e.code)
        return out.getvalue(), stop

    def out(self, name):
        return os.path.join(self.root, 'review_out', name)


class Naming(Folder):
    def test_flagged_is_edited_clean_keeps_its_name_and_no_source_changes(self):
        bad = self.entry('I999001', 'Testite', cell=SHORT)
        good = self.entry('I999002', 'Otherite')
        before = sha(bad), sha(good)
        log, stop = self.run_tool()
        self.assertIsNone(stop, log)
        self.assertEqual((sha(bad), sha(good)), before)
        self.assertEqual(sorted(f for f in os.listdir(os.path.join(self.root, 'review_out')) if f.endswith('.docx')),
                         ['I999001(Testite)_edited.docx', 'I999002(Otherite).docx'])
        self.assertEqual(len(tool_comments(self.out('I999001(Testite)_edited.docx'))), 1)
        self.assertIn('w:highlight', part(self.out('I999001(Testite)_edited.docx')))
        self.assertEqual(tool_comments(self.out('I999002(Otherite).docx')), [])
        self.assertEqual(boxes(self.out('I999002(Otherite).docx'))['Accept'], 'x')
        self.assertEqual(boxes(good)['Accept'], '')            # the stamp went into the copy only

    def test_a_rerun_adds_nothing(self):
        self.entry(cell=SHORT)
        self.run_tool()
        out = self.out('I999001(Testite)_edited.docx')
        first = len(tool_comments(out)), part(out).count('<w:highlight'), part(out).count('commentRangeStart')
        log, _ = self.run_tool()
        self.assertEqual((len(tool_comments(out)), part(out).count('<w:highlight'), part(out).count('commentRangeStart')), first)
        self.assertNotIn('REFRESHED', log)                      # its own output is not a hand edit
        self.assertFalse([f for f in os.listdir(os.path.dirname(out)) if f.endswith('.docx') and f != os.path.basename(out)])
        bdir = os.path.join(os.path.dirname(out), '.edit_backup')
        self.assertFalse(os.path.isdir(bdir) and os.listdir(bdir))

    def test_an_absent_triage_file_writes_what_no_triage_writes(self):
        self.entry(cell=SHORT)
        self.run_tool()
        out = self.out('I999001(Testite)_edited.docx')
        plain = Document(out)
        texts = [c.text for c in plain.comments]
        self.run_tool('--triage', os.path.join(self.root, 'no_such_triage.json'), '--force')
        self.assertEqual([c.text for c in Document(out).comments], texts)

    def test_a_flag_that_clears_drops_the_edited_twin(self):
        dp = self.entry(cell=SHORT)
        self.run_tool()
        make_entry(dp)                                          # the transcription is corrected
        self.run_tool()
        self.assertEqual(sorted(f for f in os.listdir(os.path.join(self.root, 'review_out')) if f.endswith('.docx')),
                         ['I999001(Testite).docx'])


class OutputNeverASource(Folder):
    def test_a_returned_output_folder_is_not_read_as_source(self):
        # 'Review_out' is '<folder>/review_out' on a case-insensitive disk: the default output folder itself
        for cell in (CELL, SHORT):
            with self.subTest(cell=cell[0]):
                shutil.rmtree(os.path.join(self.root, 'Review_out'), True)
                src = make_entry(os.path.join(self.root, 'Review_out', 'I999001(Testite).docx'), cell=cell)
                make_paper(os.path.join(self.root, 'FILES', 'I999001.pdf'))
                h = sha(src)
                self.assertEqual(C.discover(self.root), {})
                log, stop = self.run_tool()
                self.assertTrue(os.path.exists(src), log)
                self.assertEqual(sha(src), h)
                self.assertEqual(os.listdir(os.path.dirname(src)), ['I999001(Testite).docx'])

    def test_any_spelling_of_the_output_folders_is_skipped(self):
        for sub in ('review_out', 'REVIEW_OUT', 'Files/Review_Out', '.Edit_Backup'):
            make_entry(os.path.join(self.root, sub, 'I999001(Testite).docx'))
        make_entry(os.path.join(self.root, 'Files', 'I999002(Otherite).docx'))
        self.assertEqual(list(C.discover(self.root)), ['I999002'])

    def test_the_tool_refuses_to_run_on_an_output_folder_however_spelt(self):
        src = make_entry(os.path.join(self.root, 'Review_Out', 'I999001(Testite).docx'), cell=SHORT)
        h = sha(src)
        log, stop = self.run_tool(folder=os.path.join(self.root, 'Review_Out'))
        self.assertIn('own output folder', stop or '')
        self.assertEqual(sha(src), h)

    def test_a_default_output_folder_that_is_the_source_folder_is_refused(self):
        src = self.entry(cell=SHORT)
        try:
            os.symlink(os.path.join(self.root, 'Files'), os.path.join(self.root, 'review_out'), target_is_directory=True)
        except (OSError, NotImplementedError, AttributeError):
            self.skipTest('no symlinks here')
        h, listing = sha(src), sorted(os.listdir(os.path.dirname(src)))
        log, stop = self.run_tool()
        self.assertIn('refusing', stop or '', log)
        self.assertEqual(sha(src), h)
        self.assertEqual(sorted(os.listdir(os.path.dirname(src))), listing)

    def test_a_source_discovered_inside_the_output_folder_is_refused(self):
        # the collision itself, however discovery came to allow it: the source sits where the outputs go
        for cell in (CELL, SHORT):
            with self.subTest(cell=cell[0]):
                shutil.rmtree(os.path.join(self.root, 'review_out'), True)
                src = make_entry(self.out('I999001(Testite).docx'), cell=cell)
                make_paper(os.path.join(self.root, 'Files', 'I999001.pdf'))
                h = sha(src)
                with mock.patch.object(C, 'discover', lambda folder: {'I999001': src}):
                    log, stop = self.run_tool()
                self.assertIn('refusing', stop or '', log)
                self.assertTrue(os.path.exists(src))
                self.assertEqual(sha(src), h)

    def test_the_run_itself_skips_an_entry_whose_output_path_is_a_source(self):
        # past main()'s guards: _run handed a source that IS its own stale twin / output
        import argparse
        for cell in (CELL, SHORT):
            with self.subTest(cell=cell[0]):
                shutil.rmtree(os.path.join(self.root, 'review_out'), True)
                src = make_entry(self.out('I999001(Testite).docx'), cell=cell)
                pdf = make_paper(os.path.join(self.root, 'Files', 'I999001.pdf'))
                h = sha(src)
                args = argparse.Namespace(folder=self.root, inplace=False, force=False, no_logs=True, id=None, limit=None,
                                          log=None, out=None)
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    A._run(args, [src], os.path.join(self.root, 'review_out'), {'I999001': pdf}, {}, {}, {})
                self.assertIn('SKIPPED', buf.getvalue())
                self.assertEqual(sha(src), h)
                self.assertEqual([f for f in os.listdir(os.path.dirname(src)) if f.endswith('.docx')], ['I999001(Testite).docx'])

    def test_out_in_the_source_folder_is_refused(self):
        src = self.entry(cell=SHORT)
        h = sha(src)
        log, stop = self.run_tool('--out', os.path.join(self.root, 'Files'))
        self.assertIn('refusing --out', stop or '')
        self.assertEqual(sha(src), h)


INS_X = '<w:ins w:id="501" w:author="%s" w:date="2026-01-01T10:00:00Z"><w:r><w:t>x</w:t></w:r></w:ins>' % HUMAN


def _box_cells(xml):
    return re.findall(r'<w:tc>.*?</w:tc>', xml, re.S)


def edit_cell(xml, n, fn):
    """The document with its n-th table cell rewritten by fn (by position: two empty boxes are the same string)."""
    hits = list(re.finditer(r'<w:tc>.*?</w:tc>', xml, re.S))
    return xml[:hits[n].start()] + fn(hits[n].group(0)) + xml[hits[n].end():]


def _type_into(tc, run):
    return tc.replace('</w:p>', run + '</w:p>', 1) if '</w:p>' in tc else tc.replace('<w:p/>', '<w:p>' + run + '</w:p>', 1)


def _strike(tc):
    return re.sub(r'(<w:r>(?:(?!</w:r>).)*<w:t>x</w:t></w:r>)',
                  lambda m: '<w:del w:id="500" w:author="%s" w:date="2026-01-01T10:00:00Z">' % HUMAN
                            + m.group(1).replace('<w:t>x</w:t>', '<w:delText>x</w:delText>') + '</w:del>', tc, flags=re.S)


def reject_tracked(xml, strike_accept=True):
    """Track Changes on: the tool's Accept 'x' is struck out and an 'x' typed into Reject."""
    xml = edit_cell(xml, 3, lambda tc: _type_into(tc, INS_X))
    return edit_cell(xml, 1, _strike) if strike_accept else xml


def reject_untracked(xml):
    """Track Changes off: Accept cleared, 'x' typed into Reject."""
    xml = edit_cell(xml, 3, lambda tc: _type_into(tc, '<w:r><w:t>x</w:t></w:r>'))
    return edit_cell(xml, 1, lambda tc: tc.replace('<w:t>x</w:t>', '<w:t></w:t>'))


class AcceptReject(Folder):
    def decide(self, edit, cell=CELL):
        self.entry(cell=cell)
        self.run_tool()
        out = self.out(A.output_name('I999001(Testite).docx', cell is not CELL))
        self.assertEqual(boxes(out), {'Accept': 'x', 'Reject': '', 'Replace': ''})
        patch_xml(out, edit)
        return out

    def test_a_tracked_reject_is_a_decision(self):
        for cell in (CELL, SHORT):
            with self.subTest(cell=cell[0]):
                shutil.rmtree(os.path.join(self.root, 'review_out'), True)
                out = self.decide(reject_tracked, cell)
                for _ in range(2):
                    log, _stop = self.run_tool()
                    self.assertEqual(boxes(out), {'Accept': '', 'Reject': 'x', 'Replace': ''}, log)
                # the struck-out 'x' is still the reviewer's deletion, with no fresh run beside it
                acc = _box_cells(part(out))[1]
                self.assertIn('w:delText', acc)
                self.assertNotIn('<w:t>x</w:t>', acc)

    def test_a_tracked_reject_beside_the_tools_accept_is_left_as_found(self):
        out = self.decide(lambda x: reject_tracked(x, strike_accept=False))
        self.run_tool()
        self.assertEqual(boxes(out), {'Accept': 'x', 'Reject': 'x', 'Replace': ''})
        self.assertEqual(part(out).count(INS_X), 1)

    def test_an_untracked_reject_is_a_decision(self):
        out = self.decide(reject_untracked)
        self.run_tool()
        self.assertEqual(boxes(out), {'Accept': '', 'Reject': 'x', 'Replace': ''})

    def test_mark_accept_reads_tracked_runs(self):
        dp = self.entry()
        patch_xml(dp, lambda x: edit_cell(x, 3, lambda tc: _type_into(tc, INS_X)))      # a tracked 'x' in Reject
        doc = Document(dp)
        A._mark_accept(doc)
        self.assertEqual(A._cell_text(doc.tables[0].rows[0].cells[1]), '')

    def test_clear_accept_leaves_a_tracked_x_alone(self):
        dp = self.entry()
        patch_xml(dp, lambda x: edit_cell(x, 1, lambda tc: _type_into(tc, INS_X)))      # a person's tracked 'x' in Accept
        doc = Document(dp)
        self.assertFalse(A._clear_accept(doc))
        self.assertEqual(A._cell_text(doc.tables[0].rows[0].cells[1]), 'x')

    def test_a_refresh_backs_the_edited_copy_up_and_keeps_one_set_of_comments(self):
        out = self.decide(reject_tracked, SHORT)
        n = len(tool_comments(out))
        log, _ = self.run_tool()
        self.assertIn('REFRESHED', log)
        self.assertEqual(len(tool_comments(out)), n)
        self.assertTrue(os.listdir(os.path.join(os.path.dirname(out), '.edit_backup')))


class Strip(Folder):
    def test_the_strip_takes_the_tools_marks_and_nobody_elses(self):
        self.entry(cell=SHORT)
        self.run_tool()
        out = self.out('I999001(Testite)_edited.docx')
        patch_xml(out, reject_tracked)
        A._strip_tool_annotations(out)
        self.assertEqual(tool_comments(out), [])
        self.assertNotIn('w:highlight', part(out))
        self.assertNotIn('commentRangeStart', part(out))
        self.assertIn(INS_X, part(out))                         # the reviewer's tracked 'x' is still there
        self.assertIn('w:author="%s"' % HUMAN, part(out))
        self.assertEqual(Document(out).tables[2].rows[0].cells[1].text, '9.12')

    def test_a_reviewers_own_highlight_and_comment_survive_a_rerun(self):
        self.entry(cell=SHORT)
        self.run_tool()
        out = self.out('I999001(Testite)_edited.docx')
        doc = Document(out)
        name = doc.tables[1].rows[0].cells[1]
        A._highlight(name, 'green')
        doc.add_comment(A._cell_runs(name), text='checked against the paper', author=HUMAN, initials='AR')
        doc.save(out)
        log, _ = self.run_tool()
        self.assertIn('REFRESHED', log)
        self.assertIn('checked against the paper', part(out, 'word/comments.xml'))
        self.assertIn('w:val="green"', part(out))
        self.assertEqual(len(tool_comments(out)), 1)


class TrackedFix(Folder):
    findings = (X.Finding('ref_title_case', 'flag', 'reference title is in Title Case', None, 'reference', FIX),)

    def check(self, entry, *a, **k):
        """Like the real check, it reads the citation AS THE DOCUMENT NOW SHOWS IT (tracked insertions applied): the
        finding is raised while the cell is the citation in some other capitalisation than the corrected one."""
        ref = [' '.join(r[1:]).strip() for r in getattr(entry, 'raw_rows', []) if r and r[0].strip() == 'Primary Reference']
        return list(self.findings) if ref and ref[0].lower() == FIX.lower() and ref[0] != self.findings[0].fix else []

    def first_run(self):
        src = self.entry(ref=REF)
        h = sha(src)
        log, _ = self.run_tool()
        out = self.out('I999001(Testite)_edited.docx')
        self.assertIn('1 fix written', log)
        self.assertEqual(sha(src), h)
        return src, out

    def test_the_fix_is_a_case_only_tracked_change_in_the_copy(self):
        src, out = self.first_run()
        seen, struck, revs = ref_cell(out)
        self.assertEqual((seen, struck), (FIX, REF))
        self.assertEqual(revs, [('del', A.AUTHOR), ('ins', A.AUTHOR)])
        self.assertEqual(seen.lower(), struck.lower())
        self.assertEqual(ref_cell(src), (REF, '', []))

    def test_a_rerun_writes_the_fix_once(self):
        _src, out = self.first_run()
        for _ in range(2):
            log, _stop = self.run_tool()
            self.assertEqual(ref_cell(out), (FIX, REF, [('del', A.AUTHOR), ('ins', A.AUTHOR)]))
            self.assertNotIn('REFRESHED', log)
        self.assertEqual(len(tool_comments(out)), 1)

    def test_a_retyped_insertion_is_kept_and_the_citation_is_not_doubled(self):
        _src, out = self.first_run()
        mine = FIX.replace('with otherite', 'with Otherite')
        patch_xml(out, lambda x: re.sub(r'(<w:ins [^>]*>.*?)with otherite', r'\1with Otherite', x, count=1, flags=re.S))
        self.assertEqual(ref_cell(out)[0], mine)
        for _ in range(2):
            log, _stop = self.run_tool()
            seen, struck, revs = ref_cell(out)
            self.assertEqual(seen, mine, log)                   # once, as the reviewer left it
            self.assertEqual(struck, REF)                       # the deletion it replaces stays a deletion
            self.assertEqual(revs, [('del', A.AUTHOR), ('ins', A.AUTHOR)])
            self.assertIn('fix left to the reviewer', log)
        self.assertTrue(os.listdir(os.path.join(os.path.dirname(out), '.edit_backup')))

    def test_a_fix_that_reads_differently_next_run_is_not_stacked_on_the_first(self):
        _src, out = self.first_run()
        other = FIX.replace('with otherite', 'with Otherite')
        self.findings = (self.findings[0]._replace(fix=other),)
        self.run_tool()
        seen, struck, _revs = ref_cell(out)
        self.assertEqual(struck, REF)
        self.assertIn(seen, (FIX, other))
        self.assertEqual(seen.lower().count('testite, a new phosphate mineral'), 1)

    def test_a_persons_tracked_change_in_the_cell_is_left_alone(self):
        _src, out = self.first_run()
        patch_xml(out, lambda x: x.replace('w:author="%s"' % A.AUTHOR, 'w:author="%s"' % HUMAN))   # the reviewer's now
        before = ref_cell(out)
        log, _ = self.run_tool()
        self.assertEqual(ref_cell(out), before)
        self.assertIn('fix left to the reviewer', log)

    def test_a_dismissed_finding_writes_no_fix(self):
        import json
        src = self.entry(ref=REF)
        key = A.finding_keys(list(self.findings))[0]
        tri = os.path.join(self.root, 'triage.json')
        with open(tri, 'w', encoding='utf-8') as f:
            json.dump({'I999001(Testite)': {'findings': {key: {'verdict': 'dismiss'}}}}, f)
        self.run_tool('--triage', tri)
        out = self.out('I999001(Testite)_edited.docx')
        self.assertEqual(ref_cell(out), (REF, '', []))

    def test_inplace_reruns_keep_the_fix(self):
        src = self.entry(ref=REF)
        states = []
        for _ in range(4):
            log, stop = self.run_tool('--inplace')
            self.assertIsNone(stop, log)
            states.append((ref_cell(src), len(tool_comments(src)), part(src).count('<w:highlight')))
        self.assertEqual(states[0][0], (FIX, REF, [('del', A.AUTHOR), ('ins', A.AUTHOR)]))
        self.assertEqual(states[0][1], 1)
        self.assertEqual(states, [states[0]] * 4)
        left = os.path.join(self.root, 'Files', '.edit_backup')
        self.assertFalse(os.path.isdir(left) and os.listdir(left))          # no temp copy stays behind

    def test_inplace_keeps_an_insertion_a_person_retyped(self):
        src = self.entry(ref=REF)
        self.run_tool('--inplace')
        mine = FIX.replace('with otherite', 'with Otherite')
        patch_xml(src, lambda x: re.sub(r'(<w:ins [^>]*>.*?)with otherite', r'\1with Otherite', x, count=1, flags=re.S))
        for _ in range(2):
            self.run_tool('--inplace')
            self.assertEqual(ref_cell(src)[:2], (mine, REF))
            self.assertEqual(len(tool_comments(src)), 1)


class PdfRoot(Folder):
    def layout(self):
        """A reviewer's docx-only folder beside the shared folder that holds the papers."""
        mine = os.path.join(self.root, 'Reviewer')
        make_entry(os.path.join(mine, 'I999001(Testite).docx'), cell=SHORT)
        make_paper(os.path.join(self.root, 'Shared', 'I999001.pdf'))
        return mine

    def test_without_the_option_a_docx_only_folder_has_no_paper(self):
        mine = self.layout()
        log, _ = self.run_tool(folder=mine)
        self.assertIn('cell=nopdf', log)

    def test_the_pool_supplies_the_paper(self):
        mine = self.layout()
        log, stop = self.run_tool('--pdf-root', os.path.join(self.root, 'Shared'), folder=mine)
        self.assertIsNone(stop, log)
        self.assertIn('cell=match', log)
        out = os.path.join(mine, 'review_out', 'I999001(Testite)_edited.docx')
        self.assertNotIn(A.NO_MATCH, part(out, 'word/comments.xml'))
        self.assertEqual(os.listdir(os.path.join(self.root, 'Shared')), ['I999001.pdf'])   # the pool is read, never written

    def test_a_folder_with_its_own_papers_keeps_them(self):
        mine = self.layout()
        make_paper(os.path.join(mine, 'I999001.pdf'), PAPER.replace('9.123(2)', '9.999(2)'))
        log, _ = self.run_tool('--pdf-root', os.path.join(self.root, 'Shared'), folder=mine)
        self.assertNotIn('cell=match ', log)


class RegressionGates(Folder):
    """The corpus-wide cases of regression_check must be able to FAIL: pointed at a synthetic batch that breaks the
    rule each one states."""

    def gates(self):
        from pxrd_review import regression_check as R
        saved = (R.FOLDER, R._idx, R._cif, R._dft, R._cache)
        self.addCleanup(lambda: [setattr(R, n, v) for n, v in zip(('FOLDER', '_idx', '_cif', '_dft', '_cache'), saved)])
        R._init_fixtures(self.root)
        return R

    def quiet(self, fn):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn()

    def test_a_clean_batch_passes(self):
        self.entry()
        R = self.gates()
        self.assertTrue(self.quiet(R._no_errored_checks))
        self.assertEqual(self.quiet(R._severe_entries), (1, []))

    def test_an_entry_whose_checks_could_not_run_fails_the_errored_gate(self):
        self.entry()
        R = self.gates()
        with mock.patch.object(X, 'parse_entry', mock.Mock(side_effect=KeyError('no such row'))):
            self.assertFalse(self.quiet(R._no_errored_checks))

    def test_an_empty_batch_fails_the_errored_gate(self):
        os.makedirs(os.path.join(self.root, 'Files'))
        R = self.gates()
        self.assertFalse(self.quiet(R._no_errored_checks))

    def test_a_severe_entry_in_a_subfolder_is_seen_by_the_accept_policy(self):
        self.entry(cell=('19.9', '17.4', '22.3', '90', '101', '90', 'P1', '4'))
        R = self.gates()
        self.assertEqual(self.quiet(R._severe_entries), (1, ['I999001']))

    def test_a_case_over_an_empty_finding_list_fails(self):
        from pxrd_review import regression_check as R
        pred = [c[1] for c in R.CASES if c[0].startswith('lines_missing: on a table with no observed column')][0]
        with mock.patch.object(X, 'check34_lines_missing', lambda *a, **k: []):
            self.assertFalse(pred())
        X.set_powder_reader(None)


if __name__ == '__main__':
    unittest.main()
