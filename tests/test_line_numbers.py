"""Unit tests for pxrd_review.line_numbers and the language lints — pages drawn here, invented sentences.

    python3 -m unittest tests.test_line_numbers -v
"""
import os, shutil, tempfile, unittest

from pxrd_review import line_numbers as LN, lints as LI

BODY = ["The structure was solved from the diffraction data and then",
        "refined. The polyhedrons share edges, and the the framework",
        "is well distinct from that of the related phase. Bond-",
        "valence sums are relatively smaller than expected and are",
        "different than those reported, with a fairly well agreement.",
        "The sheet is comprised of bipyramids linked through sulfate.",
        "A last sentence closes the block of seven lines of the page."]


def make_pdf(path, every=1, pages=3, numbered=True, right=False, table_page=False, refs=False):
    """A manuscript of `pages` pages of 28 lines, numbered in the margin every `every` lines (left, or right).
    `table_page`: no margin numbers, but one page carries a table whose first column counts 1…12."""
    import pymupdf
    doc = pymupdf.open(); n = 0
    for p in range(pages):
        page = doc.new_page(width=595, height=842); y = 90
        for k in range(28):
            n += 1
            if numbered and n % every == 0:
                s = str(n); w = pymupdf.get_text_length(s, fontsize=8)
                page.insert_text((540, y) if right else (50 - w, y), s, fontsize=8)
            text = BODY[k % len(BODY)]
            if table_page and p == 1 and k < 12:
                text = '%d   3.25%d   100   1 1 0' % (k + 1, k)
            if refs and p == pages - 1 and k == 0:
                text = 'References'
            page.insert_text((72, y), text, fontsize=11)
            y += 24
    doc.save(path); doc.close()


class Margin(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='lines_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pdf(self, name, **kw):
        path = os.path.join(self.tmp, name); make_pdf(path, **kw)
        return path

    def test_every_line_numbered(self):
        L = LN.Lines(self.pdf('a.pdf'))
        self.assertTrue(L.numbered); self.assertEqual(L.span(), (1, 84))
        self.assertEqual(L.find('well distinct')[:2], [(1, 3, True), (1, 10, True)])
        self.assertEqual(L.find('comprised of bipyramids')[0], (1, 6, True))
        self.assertEqual(L.find('A last sentence closes')[4], (2, 35, True))        # numbering runs on across pages
        self.assertEqual(LN.place((2, 35, True)), 'p. 2, line 35')
        self.assertNotIn('84', L.pages[2].text.split())                             # the margin numbers are not the text's

    def test_a_word_broken_at_a_line_end_is_found_either_way(self):
        L = LN.Lines(self.pdf('a.pdf'))
        self.assertEqual(L.find('Bond-valence sums')[0], (1, 3, True))               # the hyphen kept
        self.assertEqual(L.find('Bondvalence sums')[0], (1, 3, True))                # … or closed up, as a text reader joins it
        self.assertEqual(L.find('bond – valence')[:1], [])                           # another word: case is the text's
        self.assertEqual(L.find('Bond – valence')[0], (1, 3, True))                  # the kind of dash and the spacing are not held against it
        self.assertEqual(L.find('no such words'), [])

    def test_every_fifth_line_and_a_right_margin(self):
        L = LN.Lines(self.pdf('b.pdf', every=5))
        self.assertTrue(L.numbered); self.assertEqual(L.pages[0].every, 5)
        self.assertEqual(L.find('well distinct')[0], (1, 3, True))                   # counted from the spacing between 5 and 10
        self.assertEqual(L.find('A last sentence')[1], (1, 14, True))
        R = LN.Lines(self.pdf('c.pdf', right=True))
        self.assertTrue(R.numbered); self.assertEqual(R.find('well distinct')[0], (1, 3, True))

    def test_a_published_page_has_none(self):
        L = LN.Lines(self.pdf('d.pdf', numbered=False))
        self.assertFalse(L.numbered); self.assertIsNone(L.span())
        self.assertEqual(L.find('well distinct')[0], (1, None, False))
        self.assertEqual(LN.place((1, None, False)), 'p. 1')
        # one page with a table whose first column counts 1…12 does not make a numbered manuscript
        T = LN.Lines(self.pdf('e.pdf', numbered=False, table_page=True))
        self.assertFalse(T.numbered)

    def test_places_as_a_phrase(self):
        self.assertEqual(LN.places([(1, 3, True), (1, 3, True), (2, 40, False)]), 'p. 1, line 3; p. 2, near line 40')
        self.assertEqual(LN.places([(n, 1, True) for n in range(1, 7)], most=2), 'p. 1, line 1; p. 2, line 1; and 4 more')

    def test_the_place_of_a_finding_from_its_anchors(self):
        L = LN.Lines(self.pdf('a.pdf'))
        self.assertEqual(LN.where(L, ['A last sentence closes the block']), 'p. 1, line 7 and elsewhere')     # twelve times: the first
        self.assertEqual(LN.where(L, ['no such words', 'x', '']), '')
        one = os.path.join(self.tmp, 'one.pdf'); make_pdf(one, pages=2)
        import pymupdf
        doc = pymupdf.open(one); doc[1].insert_text((72, 780), 'A band at 1999 cm-1 was seen once (Smith 2004; Jones 2004).', fontsize=11)
        two = os.path.join(self.tmp, 'two.pdf'); doc.save(two); doc.close()
        L = LN.Lines(two)
        self.assertEqual(LN.where(L, ['1999']), 'p. 2, near line 56')                 # a number that stands once; below the last numbered line
        self.assertEqual(LN.where(L, ['2004']), '')                                   # twice: a year as likely as the value
        self.assertEqual(LN.where(L, ['2004', 'was seen once']), 'p. 2, near line 56')     # the next anchor is tried

    def test_the_lints_give_the_place_on_a_review_copy(self):
        res = LI.lint(self.pdf('a.pdf'))
        lang = [m for m, _a in res['findings'] if m.startswith('language:')]
        self.assertTrue(any('‘well distinct’' in m and '(12 times)' in m and 'p. 1, line 3; p. 1, line 10' in m for m in lang), lang)
        self.assertTrue(any('‘the the’' in m and 'p. 1, line 2' in m for m in lang), lang)
        self.assertEqual(res['flags'], [])                                           # notes, every one
        plain = [m for m, _a in LI.lint(self.pdf('d.pdf', numbered=False))['findings'] if m.startswith('language:')]
        self.assertTrue(any('‘well distinct’' in m and 'p. 1; p. 2; p. 3' in m for m in plain), plain)

    def test_the_reference_list_is_left_out_of_the_language_notes(self):
        res = LI.lint(self.pdf('f.pdf', refs=True))
        m = next(m for m, _a in res['findings'] if '‘well distinct’' in m)
        self.assertIn('(8 times)', m)                                                # pages 1 and 2 only: page 3 opens with 'References'


class Language(unittest.TestCase):
    def rules(self, text, cells=False):
        return [(r, text[s:e]) for s, e, r, _m in LI.language_hits(text, cells)]

    def test_each_rule(self):
        t = ('The fit shows a reasonably well correlation and a very well agreement. The two are well distinct. Octahedrons and tetrahedrons '
             'share corners. It is different than before and is comprised of chains. The value is relatively lower.')
        got = self.rules(t)
        self.assertEqual([w for r, w in got if r == 'adverb before a noun'], ['reasonably well correlation', 'very well agreement'])
        self.assertEqual([w for r, w in got if r == 'plural'], ['Octahedrons', 'tetrahedrons'])
        for rule in ('well distinct', 'different than', 'comprised of', 'relatively + comparative'):
            self.assertEqual(sum(1 for r, _w in got if r == rule), 1, (rule, got))
        say = dict((w, m) for m, w in LI.language([(t, None)]))
        self.assertIn('‘good correlation’', say['reasonably well correlation']); self.assertIn('‘octahedra’', say['Octahedrons'])
        self.assertIn('‘lower’ alone', say['relatively lower'])

    def test_what_is_not_a_slip(self):
        ok = ('The values agree quite well. The data fit well, and agreement is good. Each polyhedron shares an edge; the polyhedra form chains. '
              'It comprises two chains. The density calculated from the data is 3.12 and single crystal data were used. A relatively small value. '
              'This differs from that, and that that is so had had no effect.')
        self.assertEqual(self.rules(ok), [])

    def test_a_word_written_twice(self):
        self.assertEqual(self.rules('It is found in in the the vein, and of of the rest.'), [('repeated word', 'in in'), ('repeated word', 'the the'), ('repeated word', 'of of')])
        # a .docx is read paragraph by paragraph: any word counts; a .pdf's table cells run together: only the small words
        t = 'The structure structure is layered. Crystal system Monoclinic Monoclinic Space group'
        self.assertEqual(self.rules(t), [('repeated word', 'structure structure'), ('repeated word', 'Monoclinic Monoclinic')])
        self.assertEqual(self.rules(t, cells=True), [])
        self.assertEqual(self.rules('0.005 to to 0.014 and 0.01 to to to 0.02', cells=True), [])        # a table's 'to' between numbers; a word three times over
        self.assertEqual(self.rules('Structure structure and U U distances'), [])                       # a heading run into its text; a symbol

    def test_one_line_a_phrase_with_its_count(self):
        got = LI.language([('It is comprised of A. It is Comprised of B.', None), ('And comprised  of C.', None)])
        self.assertEqual(len(got), 1)
        self.assertIn('(3 times)', got[0][0]); self.assertEqual(got[0][1], 'comprised of')
        placed = LI.language([('x comprised of y', lambda i: 'p. 4, line 9'), ('z comprised of w', lambda i: 'p. 5, line 2')])
        self.assertTrue(placed[0][0].endswith('(2 times) — p. 4, line 9; p. 5, line 2'), placed)

    def test_no_note_reads_as_a_finding(self):
        from pxrd_review import proposal as PR
        t = ('A reasonably well agreement, well distinct, polyhedrons, different than, comprised of, relatively larger, the the.')
        for m, _a in LI.language([(t, None)]):
            self.assertTrue(m.startswith('language: '), m)
        res_lines = ['note: ' + m for m, _a in LI.language([(t, None)])]
        self.assertEqual(len(res_lines), 7)
        # 'different than' holds the letters of a flag word: the lint's grade is its severity, never its wording
        self.assertTrue(any(PR._FLAG.search(ln) for ln in res_lines))


if __name__ == '__main__':
    unittest.main()
