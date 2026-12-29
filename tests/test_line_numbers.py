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


def page_of(doc, lines, numbers=(), right_numbers=(), size=11, x=72, top=90, step=24):
    """One page: `lines` = texts (or (x, text)) down the page; `numbers` / `right_numbers` = {line index: number} in a margin."""
    import pymupdf
    page = doc.new_page(width=595, height=842)
    for k, ln in enumerate(lines):
        xx, text = ln if isinstance(ln, tuple) else (x, ln)
        y = top + k * step if not isinstance(step, (list, tuple)) else top + step[k]
        if k in dict(numbers):
            n = str(dict(numbers)[k]); page.insert_text((50 - pymupdf.get_text_length(n, fontsize=8), y), n, fontsize=8)
        if k in dict(right_numbers):
            page.insert_text((548, y), str(dict(right_numbers)[k]), fontsize=8)
        if text:
            page.insert_text((xx, y), text, fontsize=size)
    return page


class Layouts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='lines2_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def save(self, doc, name='x.pdf'):
        path = os.path.join(self.tmp, name); doc.save(path); doc.close()
        return path

    def test_a_proof_numbered_in_both_margins(self):
        # two columns of text, the left numbered 1–20 in the left margin, the right 21–40 in the right margin
        import pymupdf
        doc = pymupdf.open()
        for p in range(3):
            page = doc.new_page(width=595, height=842)
            for k in range(20):
                y = 90 + 24 * k
                a, b = str(1 + k + 40 * p), str(21 + k + 40 * p)
                page.insert_text((50 - pymupdf.get_text_length(a, fontsize=8), y), a, fontsize=8)
                page.insert_text((548, y), b, fontsize=8)
                page.insert_text((60, y), 'left column words row%d page%d here' % (k, p), fontsize=9)
                page.insert_text((310, y), 'right column words item%d page%d there' % (k, p), fontsize=9)
        L = LN.Lines(self.save(doc))
        self.assertTrue(L.numbered); self.assertEqual(len(L.pages[0].columns), 2)
        self.assertEqual(L.find('row3 page0')[0], (1, 4, True))
        self.assertEqual(L.find('item3 page0')[0], (1, 24, True))                    # the right margin's number, not the left's
        self.assertNotIn(' 24 ', ' ' + L.pages[0].text + ' ')                        # neither margin's numbers are the text's

    def test_every_fifth_line_is_counted_not_measured(self):
        import pymupdf
        doc = pymupdf.open(); n = 0
        for p in range(3):
            gaps = []; y = 0
            for k in range(25):
                y += 24 + (14 if k == 11 else 0)                                     # a wider gap before the twelfth line: a heading's space
                gaps.append(y)
            lines = ['line%d of page%d and its words' % (k + 1, p) for k in range(25)]
            page_of(doc, lines, numbers={k: n + k + 1 for k in range(25) if (n + k + 1) % 5 == 0}, step=gaps)
            n += 25
        L = LN.Lines(self.save(doc))
        self.assertTrue(L.numbered); self.assertEqual(L.pages[0].every, 5)
        self.assertEqual(L.find('line12 of page0')[0], (1, 12, True))                # not 13: counted on the lines, whatever the gap
        self.assertEqual(L.find('line14 of page0')[0], (1, 14, True))
        self.assertEqual(L.find('line3 of page1')[0], (2, 28, True))

    def test_a_footnote_under_the_last_line_and_a_missing_number(self):
        import pymupdf
        doc = pymupdf.open(); n = 0
        for p in range(3):
            lines = ['line%d of page%d and its words' % (k + 1, p) for k in range(28)] + ['a footnote of page%d set below' % p]
            page_of(doc, lines, numbers={k: n + k + 1 for k in range(28) if (n + k + 1) % 5 == 0})
            n += 28
        L = LN.Lines(self.save(doc, 'f.pdf'))
        self.assertEqual(L.find('line28 of page0')[0], (1, 28, True))                # past the last printed number, still counted
        self.assertEqual(L.find('line1 of page1')[0], (2, 29, True))
        self.assertFalse(L.find('a footnote of page0')[0][2])                        # the next page starts at 29: this is no line 29, it is 'near'
        doc = pymupdf.open()
        for p in range(3):
            page_of(doc, ['row%d of page%d and its words' % (k + 1, p) for k in range(20)],
                    numbers={k: 20 * p + k + 1 for k in range(20) if not (p == 0 and k == 6)})
        L = LN.Lines(self.save(doc, 'm.pdf'))
        self.assertEqual(L.find('row7 of page0')[0], (1, 7, True))                   # its number is missing; the lines either side settle it

    def test_a_table_that_counts_its_rows_is_no_line_numbering(self):
        import pymupdf
        doc = pymupdf.open()
        for p in range(4):
            rows = ['3.25%d  100  1 1 0  3.24%d  98' % (k, k) for k in range(30)]
            page_of(doc, rows, numbers={k: k + 1 for k in range(30)})
        L = LN.Lines(self.save(doc))
        self.assertFalse(L.numbered)

    def test_a_number_is_found_whole_and_an_accent_is_no_obstacle(self):
        import pymupdf
        doc = pymupdf.open()
        for p in range(2):
            lines = ['The value 12.3567 and the bond 2.356 follow.' if p == 0 else 'Only 135.571 stands here, with 35.57 once.',
                     'J\u00e1chymov ore was studied, in \u00e5ngstr\u00f6m units.'] + ['filler line %d of page %d with words' % (k, p) for k in range(10)]
            page_of(doc, lines, numbers={k: 12 * p + k + 1 for k in range(12)})
        L = LN.Lines(self.save(doc))
        self.assertEqual(L.find('2.356'), [(1, 1, True)])                            # not inside 12.3567
        self.assertEqual(LN.where(L, ['35.57']), 'p. 2, line 13')                    # 135.571 is another number
        self.assertEqual(L.find('J\u00e1chymov ore')[0], (1, 2, True))
        self.assertEqual(L.find('Ja\u0301chymov ore')[0], (1, 2, True))               # a letter and its combining accent: one letter, however it is stored
        self.assertEqual(LN._fold('A\u030angstro\u0308m'), LN._fold('\u00c5ngstr\u00f6m'))

    def test_the_readers_get_the_text_without_the_margin_numbers(self):
        from pxrd_review import paper_extract as PE
        path = os.path.join(self.tmp, 'n.pdf'); make_pdf(path)
        text = PE.text_of(path)
        self.assertIn('solved from the diffraction data and then refined.', text)      # a sentence across two numbered lines, whole
        self.assertNotRegex(text, r'\bthen \d+ refined')
        plain = os.path.join(self.tmp, 'u.pdf'); make_pdf(plain, numbered=False)
        self.assertIs(PE._page_texts(plain)[0], PE._page_texts_raw(plain)[0])        # a document with no line numbers: the very same pages

    def test_the_reference_list_alone_is_left_out(self):
        import pymupdf
        doc = pymupdf.open()
        page_of(doc, ['Mineral   References', 'quartz    this study', 'The sheet is comprised of chains.'] + ['body line %d' % k for k in range(9)],
                numbers={k: k + 1 for k in range(12)})                               # a table's column head reads 'References' too
        page_of(doc, ['It is well distinct from the rest.', 'References', 'Smith, A. (2031) A paper comprised of words. J. 1, 2.',
                      'Jones, B. (2032) Another. J. 3, 4.'] + ['ref line %d' % k for k in range(8)], numbers={k: 13 + k for k in range(12)})
        page_of(doc, ['more refs and the the end of them', 'Table 1. The polyhedrons of the structure.', 'A caption line.'] + ['row %d' % k for k in range(9)],
                numbers={k: 25 + k for k in range(12)})
        path = self.save(doc)
        got = ' | '.join(m for m, _a in LI.lint(path)['findings'] if m.startswith('language:'))
        self.assertIn('‘comprised of’', got); self.assertNotIn('(2 times)', got)      # the body's, not the reference title's
        self.assertIn('‘well distinct’', got)                                        # the page with the column head was not taken for the list's start
        self.assertIn('‘polyhedrons’', got)                                          # a caption after the list is read again
        self.assertNotIn('‘the the’', got)                                           # inside the list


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
        self.assertEqual(self.rules('sites As As and In In; made of by by-products and an an- isotropic one; X-ray ray paths', cells=True), [])
        self.assertEqual(self.rules('the X-ray ray and in-plane plane'), [])                           # a compound and the word
        # after a symbol or a figure number the slip is still one; opening a sentence it is too
        self.assertEqual(self.rules('O2 is is bonded to Ca. See Fig. 2 in in the text. The the bond is short.', cells=True),
                         [('repeated word', 'is is'), ('repeated word', 'in in'), ('repeated word', 'The the')])
        # a .docx table row comes with a tab between its cells: each cell on its own
        self.assertEqual([w for _m, w in LI.language([(c, None) for c in 'Crystal system\tMonoclinic\tMonoclinic'.split('\t')])], [])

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
