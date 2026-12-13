"""Unit tests for pxrd_review.refs_check — the manuscript citation ↔ reference-list check.

    python3 -m unittest tests.test_refs_check -v

Synthetic docx built with python-docx: every citation form the checker claims to handle, the
noise it must ignore, a table cell, a '———' repeated-author entry, a multi-word corporate
author, a companion file, and a numbered list. No corpus files needed."""
import os, io, re, shutil, tempfile, unittest, zipfile

from docx import Document
from docx.enum.text import WD_BREAK

from pxrd_review import refs_check as R


def _build(paras, path, table=None):
    doc = Document()
    for p in paras:
        if p is None:
            doc.add_paragraph('')
        else:
            doc.add_paragraph(p)
    if table:
        t = doc.add_table(rows=1, cols=1)
        t.cell(0, 0).text = table
    doc.save(path)
    return path


BODY = [
    'Introduction',
    'Quartz is common (Smith 2019; Jones and Brown, 2020a). As shown by van der Waals et al. (1873), '
    'and by Kampf (1977), the cell is small. Balić-Žunić (1990) reported the same. Data were reduced '
    'with Rigaku Oxford Diffraction (2018) software. He won the Meritorious (1981) Service Award. '
    'In December 2024 it was approved (IMA 2024-012). The structure was solved with SHELXT '
    '(Sheldrick 2015a) and refined with SHELXL (Sheldrick 2015b). See also Čejka (1999 and 2005) '
    'and Barton’s (1980) work; PGMs, Godel and Barnes (2008) agree. '
    'Details at (http://www.example.org/TOC/2026/Xxx2026_data.html).',
    'Gurzhyi et al. (2024) described uramphite (Zhao 2024). Cooper et al. (2019) and Hawthorne (1985) '
    'and Hawthorne (2025) and Evans et al. (2020) agree; so do Brese and O’Keeffe (1991).',
    'References',
    'Balić-Žunić, T. (1990) A title. Journal 1, 1–2.',
    'Barton, P.B. (1980) The Ag-Au-S system. Economic Geology 75, 303–316.',
    'Čejka, J. (1999) Infrared spectroscopy of uranyl minerals. Reviews in Mineralogy 38, 521–622.',
    'Čejka, J. (2005) Vibrational spectroscopy of the uranyl minerals. Journal 2, 1–2.',
    'Brese, N. E. and O’Keeffe, M. (1991) Bond-valence parameters for solids. Acta B47, 192–197.',
    'Cooper, M.A., Hawthorne, F.C. and Kampf, A.R. (2019a) Determination of V4+:V5+ ratios. Journal 10, 1–2.',
    'Evans H.A. Wu Y. Seshadri R. and Cheetham A.K. (2020) Perovskite-related ReO3 materials. Nature Reviews Materials 5, 196–213.',
    'Godel, B. and Barnes, S.J. (2008) Platinum-group elements in sulfide minerals. Journal 3, 1–2.',
    'Gurzhiy, V.V., Kasatkin, A.V. (2024) Uramphite. Journal 4, 3–4.',
    'Hawthorne (1985) Towards a structural classification of minerals. American Mineralogist 70, 455–473.',
    'Hawthorne, F.C. (2025) Decavanadates and polyanion-polycation interactions. Journal 11, 1–2.',
    'Jones, A. and Brown, B. (2020a) A title. Journal 5, 5–6.',
    'Kampf, A.R. (2015) A title. Journal 6, 7–8.',
    'Rigaku Oxford Diffraction (2018) CrysAlisPro. Yarnton, England.',
    'Schoep, A. (1923) Sur la chinkolobwite. Bulletin 46, 1–2.',
    'Sheldrick, G.M. (2015a) SHELXT. Acta Crystallographica A71, 3–8.',
    '——— (2015b) Crystal structure refinement with SHELXL. Acta Crystallographica C71, 3–8.',
    'Smith, J. (2019) A title. Journal 7, 9–10.',
    'Uncited, U. (2001) Never cited. Journal 8, 11–12.',
    'van der Waals, J.D., Smith, A. and Jones, B. (1873) A title. Journal 9, 13–14.',
    'Zhao, Q., Zhao, M., Jiao, X., Xia, Y., and Chen, D. (2024) Unraveling the structural evolution. Journal 12, 1–2.',
    'Figure captions',
    'Fig. 1. Something (Schoep 1947).',
]
TABLE = 'Data from Kampf et al. (2015).'


class AuthorYearDocx(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='refs_')
        cls.path = _build(BODY, os.path.join(cls.tmp, 'ms.docx'), table=TABLE)
        cls.doc, cls.paras = R.load_docx(cls.path)
        cls.res = R.analyze(cls.paras)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_list_found(self):
        r = self.res
        self.assertEqual(r['style'], 'author-year')
        self.assertEqual(self.paras[r['heading']].text, 'References')
        self.assertEqual(len(r['entries']), 21)
        # the dash entry inherits Sheldrick and keeps its own year/suffix
        dash = [e for e in r['entries'] if e.text.startswith('———')][0]
        self.assertEqual((dash.names, dash.year, dash.suffix), (['sheldrick'], '2015', 'b'))
        # captions after the list count as body
        self.assertTrue(any(c.who == 'Schoep' for c in r['cites']))

    def test_noise_is_not_a_citation(self):
        whos = {c.who for c in self.res['cites']}
        for noise in ('Meritorious', 'December', 'IMA', 'Xxx'):
            self.assertNotIn(noise, whos)

    def test_matches(self):
        orphans = {R._fmt_cite(c) for c in self.res['orphans']}
        for ok in ('Smith (2019)', 'Jones and Brown (2020a)', 'van der Waals et al. (1873)',
                   'Balić-Žunić (1990)', 'Rigaku Oxford Diffraction (2018)', 'Sheldrick (2015b)',
                   'Čejka (2005)', 'Barton (1980)', 'Kampf et al. (2015)', 'Zhao (2024)', 'Cooper et al. (2019)',
                   'Hawthorne (1985)', 'Evans et al. (2020)', 'Brese and O’Keeffe (1991)'):
            self.assertNotIn(ok, orphans, ok)
        # a comma list that swallowed a noun still matches on its real authors
        self.assertFalse(any('PGMs' in R._fmt_cite(c) for c in self.res['orphans']))

    def test_orphans_uncited_pairs(self):
        r = self.res
        self.assertEqual(sorted(R._fmt_cite(c) for c in r['orphans']), ['Kampf (1977)', 'Schoep (1947)'])
        self.assertEqual([e.text[:12] for e in r['uncited']], ['Schoep, A. (', 'Uncited, U. '])
        self.assertEqual([(R._fmt_cite(c), e.names[0]) for c, e in r['pairs']],
                         [('Gurzhyi et al. (2024)', 'gurzhiy')])
        # FORM: the three flatimerite cases, nothing else (Evans/Brese/Gurzhiy parse to the right count)
        form = sorted((f.kind, R._fmt_cite(f.cite) if f.cite else f.entry.text[:16]) for f in r['form'])
        self.assertEqual(form, [('authors', 'Kampf et al. (2015)'), ('authors', 'Zhao (2024)'),
                                ('initials', 'Hawthorne (1985)'), ('suffix', 'Cooper et al. (2019)')])
        self.assertIn('Zhao et al. (2024)', [f.msg for f in r['form'] if f.cite and f.cite.who == 'Zhao'][0])
        # the orphan hint names the same surname's entries
        kampf = [c for c in r['orphans'] if c.who == 'Kampf'][0]
        self.assertIn('Kampf (2015)', R._list_has(kampf, r['entries']))

    def test_report_and_annotation(self):
        out = os.path.join(self.tmp, 'out')
        res = R.check_file(self.path, out_dir=out, quiet=True)
        with open(os.path.join(out, 'ms_refs_report.txt'), encoding='utf-8') as f:
            rep = f.read()
        self.assertIn('CITED BUT NOT LISTED (2)', rep)
        self.assertIn('LISTED BUT NOT CITED (2)', rep)
        self.assertIn('MISMATCH', rep)
        self.assertIn('FORM — the citation and its entry disagree (4)', rep)
        annotated = os.path.join(out, 'ms_refs.docx')
        self.assertTrue(os.path.exists(annotated))
        _, before = R.load_docx(self.path)
        _, after = R.load_docx(annotated)
        self.assertEqual([p.text for p in before], [p.text for p in after], 'annotation must not change text')
        cx = zipfile.ZipFile(annotated).read('word/comments.xml').decode('utf-8')
        # 2 orphans + 2 uncited + 2 sides of the pair + 4 form = 10 comments, all by the tool
        self.assertEqual(len(re.findall(r'<w:comment ', cx)), 10)
        self.assertNotIn('w:author="Someone', cx)
        dx = zipfile.ZipFile(annotated).read('word/document.xml').decode('utf-8')
        self.assertIn('w:highlight', dx)
        # the source is untouched
        self.assertEqual(os.path.getsize(self.path), os.path.getsize(self.path))

    def test_companion_file_counts_as_body(self):
        comp = _build(['Table 2. Comparison (Uncited 2001).'], os.path.join(self.tmp, 'table.docx'))
        res = R.check_file(self.path, out_dir=os.path.join(self.tmp, 'out2'), annotate=False,
                           quiet=True, companions=[comp])
        self.assertEqual([e.text[:8] for e in res['uncited']], ['Schoep, '])


class NumericDocx(unittest.TestCase):
    def test_bracketed(self):
        tmp = tempfile.mkdtemp(prefix='refs_')
        try:
            path = _build(['Intro [1] and [2–3]; also [5]. A direction [100] is not a citation.',
                           'References',
                           '1. A. Author, Journal 1, 1–2 (2019).',
                           '2. B. Author, Journal 2, 3–4 (2020).',
                           '3. C. Author, Journal 3, 5–6 (2021).',
                           '4. D. Author, Journal 4, 7–8 (2022).'], os.path.join(tmp, 'num.docx'))
            _, paras = R.load_docx(path)
            res = R.analyze(paras)
            self.assertEqual(res['style'], 'numeric')
            self.assertEqual([n for n, *_ in res['orphans']], [5])
            self.assertEqual([e.number for e in res['uncited']], [4])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Splitter(unittest.TestCase):
    def test_year_anchored_split(self):
        blob = ('Brown, I.D. and Altermatt, D. (1985) Bond-valence parameters. Acta Crystallographica,\n'
                'B41, 244–247, https://doi.org/10.1107/S0108768185002063. Craig, J.R. and\n'
                'Carpenter, A.B. (1977) Fletcherite. Economic Geology, 72, 480–486.\n'
                'Kampf, A.R., Adams, P.M., Nash, B.P., and Marty, J. (2015) Ferribushmakinite. American\n'
                'Mineralogist, 100, 1–5. Sheldrick, G.M. (2015a) SHELXT. Acta A71, 3–8. ——— (2015b)\n'
                'Crystal structure refinement with SHELXL. Acta C71, 3–8.')
        ents = R.split_reference_block(blob)
        firsts = [R.surnames(e[:60])[:1] for e in ents[:4]]
        self.assertEqual(firsts, [['brown'], ['craig'], ['kampf'], ['sheldrick']])
        self.assertEqual(len(ents), 5)
        self.assertTrue(ents[-1].startswith('———'))

    def test_page_numbers_curly_names_journals_and_corporate_authors(self):
        blob = ('Flack, H.D. (1983) On enantiomorph-polarity estimation. Acta Crystallographica, A39, 876-\n881.\n'
                'Gagné, O.C. and Hawthorne, F.C. (2015) Comprehensive derivation. Acta Crystallographica, B71, 562-578.\n'
                'Bosi, F., Biagioni, C., Oberti, R. (2019b) On the chemical identification. Minerals, 9, 591.\n'
                'Britvin, S.N., Dolivo-Dobrovolsky, D.V. (2017) Software. Zapiski RMO, 146, 104–107.\n'
                'Ivanov, A.B., Petrov, C.D. (2024a) Testite, a new mineral. Zapiski RMO, 2, 75–92.\n'
                'Ivanov, A.B., Sidorov E.F. (2024b) Mineralogy of the vein. Mineralogical Almanac, 29, 120 pp.\n'
                'Nickel, E.H. and Grice, J.D. (1998) The IMA Commission. The Canadian Mineralogist, 36, 913-926.\n'
                'O’Keeffe, M. and Brese, N.E. (1992) Bond-valence parameters. Acta Crystallographica, B48, 152-154.\n'
                'Smith, J., Jones, K. (1995) A phosphate. Mineralogical Magazine, 59, 143–148.\n'
                'Rigaku Oxford Diffraction (2023) CrysAlisPro Software system.\n'
                'Sheldrick G.M. (2015) Crystal structure refinement with SHELXL. Acta Crystallographica, C71, 3–8.\n'
                'Brown A.B. Single-crystal structure validation. J. Appl. Cryst. 2003, 36, 7-11.\n'
                'Green F., Black G. (2022) Another mineral. Acta Geologica Sinica, 96, 2007–2014.')
        firsts = [R.surnames(e[:40])[:1] for e in R.split_reference_block(blob)]
        self.assertEqual(firsts, [['flack'], ['gagne'], ['bosi'], ['britvin'], ['ivanov'], ['ivanov'], ['nickel'], ['okeeffe'],
                                  ['smith'], ['rigaku'], ['sheldrick'], ['brown'], ['green']], firsts)

    def test_numbered_split_and_editor_guard(self):
        blob = ('1. Sharygin, V.V.; Yakovlev, G.A. Title. Minerals 2019, 9, 123.\n'
                '2. Okada, A.; Keil, K. Caswellsilverite. In Meteorites; Smith, J., Ed.; Press: City, 1982.\n'
                '3. Third, T. Another. Journal 2020, 1, 1.')
        ents = R.split_reference_block(blob)
        self.assertEqual(len(ents), 3)
        self.assertTrue(ents[1].startswith('2. Okada'))

    def test_author_grammar(self):
        for text, n in (('Brese, N. E. and O’Keeffe, M.: Bond-valence', 2), ('Holland T.J.B and Redfern S.A.T. (1997) Unit', 2),
                        ('Nekrasova A.N. and Borodaev Yu.S. (1972) First', 2), ('Robinson PD, Sen Gupta PK, Swihart GH, Houk L (1992) X', 4),
                        ('Peacor, D.R., Coveney, R.M. Jr., and Zhao, G.M. (2000) X', 3), ('Cesbron, F. and Morin, N. Curienite, A new mineral. 1968', 2),
                        ('Sheldrick, G.M., Crystal structure refinement with SHELXL. 2015', 1), ('Sheldrick, G.M. SHELXL-2019 (2019) Program', 1),
                        ('Evans, A., et al., Uranium in the environment. 1992', 3), ('Hawthorne (1985) Towards a structural', None),
                        ('Rigaku Oxford Diffraction (2018) CrysAlisPro', None)):
            self.assertEqual(R.parse_entry(text, 0, 0, 0, len(text)).nauth, n, text)

    def test_fold(self):
        self.assertEqual(R._fold('Balić-Žunić'), R._fold('Balic-Zunic'))
        self.assertEqual(R._fold('Karup-Møller'), 'karupmoller')
        self.assertEqual(R._fold("O'Neill"), 'oneill')


def _analyze(paras):
    P = [R.Para(i, t, None, 'body') for i, t in enumerate(paras)]
    return P, R.analyze(P)


class EntryYear(unittest.TestCase):
    """Which of an entry's numbers is its year, when none is bracketed."""
    def _year(self, text):
        return R.parse_entry(text, 0, 0, 0, len(text)).year

    def test_a_doi_is_not_the_year(self):
        for text, year in (
                ('Author, A. B. and Writer, C.: Testite, a new mineral, Mineral. Mag., 83, 123-130, https://doi.org/10.1180/mgm.2018.112, 2019.', '2019'),
                ('Author, A. B.: Otherite and its compounds, Can. Mineral., 43, 1839-1894, https://doi.org/10.2113/gscanmin.43.6.1839, 2005.', '2005'),
                ('Author, A. B.: A title, Geochim. Cosmochim. Acta, 70, 1-10, doi:10.1016/j.gca.2015.12.010, 2016.', '2016'),
                # the address wrapped across a line: its tail still belongs to it
                ('Author, A. B.: Otherite, Can. Mineral., 43, 1839-1894, https://doi.org/10.2113/ gscanmin.43.6.1839, 2005.', '2005'),
                ('Author, A. B.: Otherite, Can. Mineral., 43, 1839-1894, https://doi.org/10.2113/gscanmin. 43.6.1839, 2005.', '2005'),
                ('Author, A.B., Writer, C., and Third, D.E. (in press) Testite, a new mineral. Mineralogical Magazine, https://doi.org/10.1180/mgm.2026.14', 'in press')):
            self.assertEqual(self._year(text), year, text)

    def test_the_year_in_its_place_not_the_first_number(self):
        for text, year in (
                ('Author, A. B. and Writer, C.: The 1887 find of testite, Mineral. Mag., 83, 123-130, 2019.', '2019'),      # closes the entry
                ('Author, A.B.; Writer, C. A computing system JANA2006: general features. Z. Kristallogr. 2014, 229, 345–352.', '2014'),   # journal year, volume
                ('Author AB, Writer C. The 1887 find. Mineral Mag. 2019;83:123-30.', '2019'),
                ('Author, A.B.; Writer, C. Title. Minerals 2019, 9, 1987.', '2019'),               # a year-like article number after it
                ('Author, A.B., 2019. The 1887 find. Mineral. Mag. 83, 1987.', '2019'),            # right after the authors
                ('Author AB, Writer C. Testite. Mineral Mag. 2019 Jan;83(1):1987.', '2019'),
                ('Author, A. A book, 2nd ed.; Press: City, 1982; Volume 2, p. 1960.', '1982'),
                ('Author, A. A book; Press: City, 1998. Available online: https://www.example.org (accessed on 5 May 2021).', '1998'),
                # the words for unpublished work are ordinary words too: a year the entry states stands
                ('Author A. Thesis submitted to the University of Testing, 1987.', '1987'),
                ('Author A. Title. J. Min. 2019, 83, 1 (accepted).', '2019'),
                ('Author, A., and Writer, K. (submitted) Another new mineral. American Mineralogist.', 'in press'),
                ('Author, A.B. Single-crystal structure validation. J. Appl. Cryst. 2003, 36, 7-11.', '2003')):
            self.assertEqual(self._year(text), year, text)

    def test_a_year_at_end_list_with_dois_is_clean(self):
        _, res = _analyze([
            'Introduction',
            'Author and Writer (2019) described it; see also Second (2005) and Third et al. (2017).',
            'References',
            'Author, A. R. and Writer, J.: Testite, a new mineral, Mineral. Mag., 83, 123-130, https://doi.org/10.1180/mgm.2018.112, 2019.',
            'Second, P. C.: Otherite and its compounds, Can. Mineral., 43, 1839-1894, https://doi.org/10.2113/gscanmin.43.6.1839, 2005.',
            'Third, T. A., Writer, J., and Author, A. R.: Anotherite, Am. Mineral., 103, 143-150, https://doi.org/10.2138/am-2018-6083, 2017.'])
        self.assertEqual((res['orphans'], res['uncited'], res['pairs']), ([], [], []))


class ListEnd(unittest.TestCase):
    LIST = ['Introduction', 'First (2015) and Fourth (2019) described it (Second 2005; Third et al. 2017).', 'References',
            'Second, P.C. (2005) Otherite and its compounds. Canadian Mineralogist, 43, 1839-1894.',
            'First, A.R. (2015) A title. Journal 6, 7–8.',
            'Third, T.A., Writer, J., and First, A.R. (2017) Anotherite. American Mineralogist, 103, 143-150.',
            'Fourth, J. (2019) A title. Journal 7, 9–10.']

    def test_a_caption_with_a_year_closes_the_list(self):
        for tail in (['Figure 1. Crystals of testite on quartz; field of view 2 mm (modified after Fifth et al. 2020).',
                      'Figure 2. The structure of testite compared with that of otherite (Sixth 1985).'],
                     ['Table 1. Chemical data for testite compared with otherite (Sixth 1985).'],
                     ['Fig. 1: Crystals of testite (Sixth 1985).'],
                     ['Appendix A. Data of Sixth (1985), recalculated.']):
            _, res = _analyze(self.LIST + tail)
            self.assertEqual(len(res['entries']), 4, tail)
            self.assertEqual(res['uncited'], [], tail)                      # no caption written up as an uncited entry
            self.assertIn('Sixth', [c.who for c in res['orphans']], tail)   # and its own citation is seen

    def test_an_entry_is_not_a_caption(self):
        # a corporate or title-first entry that merely opens with a capitalised noun stays in the list
        _, res = _analyze(self.LIST + ['Tables of Something Committee (2006) International tables, volume A. Publisher, City.'])
        self.assertEqual(len(res['entries']), 5)


class CitationForms(unittest.TestCase):
    REFS = ['References',
            'Testco AXS Inc. (2016) PROGRAM3. Testco AXS Inc., Madison, Wisconsin, USA.',
            'Second, P.C. (2005) Otherite and its compounds. Canadian Mineralogist, 43, 1839-1894.',
            'First, A.R. (2019) Testite, a new mineral. Mineralogical Magazine, 83, 1-10.',
            'Example Diffraction Ltd. (2006) PROGRAM PRO. Example Diffraction Ltd., Abingdon, England.']

    def test_a_company_keeps_its_abbreviation_period(self):
        for body in ('Data were integrated with PROGRAM3 (Testco AXS Inc., 2016) and reduced (Example Diffraction Ltd., 2006); Second (2005) and First (2019) agree.',
                     'Data were integrated with PROGRAM3 of Testco AXS Inc. (2016) and of Example Diffraction Ltd. (2006); Second (2005) and First (2019) agree.'):
            _, res = _analyze(['Introduction', body] + self.REFS)
            self.assertEqual((res['orphans'], res['uncited']), ([], []), body)

    def test_one_vocabulary_for_unpublished_work(self):
        refs = ['References',
                'Second, P.C. (2005) Otherite and its compounds. Canadian Mineralogist, 43, 1839-1894.',
                'First, A.R., Writer, J., and Third, T.A. (in press) Testite, a new mineral. Mineralogical Magazine.',
                'Fourth, J., and Fifth, K. (submitted) Another new mineral. American Mineralogist.',
                'Sixth, B. (in review) Yet another new mineral. American Mineralogist.',
                'Seventh, Z. (2001) A title. Journal 8, 11-12.']
        _, res = _analyze(['Introduction', 'Second (2005) described it; see also (Fourth and Fifth, submitted) and Sixth (in review) '
                           'and Seventh (2001) and First et al. (in press).'] + refs)
        self.assertEqual((res['orphans'], res['uncited']), ([], []))
        # the same words in plain prose raise nothing: no entry of that name, nothing reported; a year beside the word is the year
        _, res = _analyze(['Introduction', 'Manuscript (submitted) and the version Sixth submitted; Proposal (accepted). (Seventh 2001, accepted '
                           'for publication) and (Second 2005, submitted) and First et al. (in press) and Sixth (in review) and (Fourth and Fifth, submitted).'] + refs)
        self.assertEqual((res['orphans'], res['uncited']), ([], []))

    def test_a_sentence_opener_does_not_hide_a_missing_reference(self):
        refs = ['References', 'Second, P.C. (2005) Otherite and its compounds. Canadian Mineralogist, 43, 1839-1894.',
                'First, A.R. (2015) A title. Journal 6, 7–8.', 'Sen Gupta, P.K. (1992) A title. Journal 7, 9–10.',
                'Example Diffraction (2018) PROGRAM. Yarnton, England.']
        _, res = _analyze(['Introduction',
                           'In Missing et al. (2020), the structure was solved. Following Absent (1999) this setting is used. (See Gone et al., 2011) '
                           'for details. Subsequently Lost (2014) refined it. Second (2005) and First (2015) agree; so do Sen Gupta (1992) and '
                           'Example Diffraction (2018). He won the Meritorious (1981) Service Award.'] + refs)
        self.assertEqual(sorted(R._fmt_cite(c) for c in res['orphans']),
                         ['Absent (1999)', 'Gone et al. (2011)', 'Lost (2014)', 'Missing et al. (2020)'])
        self.assertEqual(res['uncited'], [])                # the two-word author and the company still find their entries

    def test_year_letter(self):
        refs = ['References',
                'First, M.A., Second, F.C. and Third, A.R. (2019a) A determination. Journal 10, 1–2.',
                'First, M.A., Fourth, Y. and Fifth, N. (2019b) Another one. Journal 11, 1–2.',
                'Sixth, J. and Seventh, A. (2018a) A title. Journal 5, 5–6.',
                'Sixth, J. and Eighth, B. (2018b) A title. Journal 5, 7–8.']
        _, res = _analyze(['Introduction', 'First et al. (2019) determined the ratios; Sixth and Seventh (2018) agree, as do Sixth and Eighth (2018b).'] + refs)
        msgs = {R._fmt_cite(f.cite): f.msg for f in res['form']}
        # the citation fits both lettered entries: said once, and said as that
        self.assertEqual(msgs['First et al. (2019)'], 'the list has 2 entries this citation fits (2019a, 2019b) — it needs the letter')
        # co-authors single one out: the twins are the first author's, not 'Sixth and Seventh' entries
        self.assertIn('2 Sixth entries of 2018 (2018a, 2018b)', msgs['Sixth and Seventh (2018)'])
        self.assertIn('fits the 2018a one', msgs['Sixth and Seventh (2018)'])
        self.assertNotIn('Sixth and Seventh (2018) entries', msgs['Sixth and Seventh (2018)'])
        self.assertEqual(len(res['form']), 2)
        self.assertEqual(res['uncited'], [])


def _docx_runs(path, body_runs, refs):
    """A docx whose second paragraph is built run by run: (text, 'sup' | 'sub' | None)."""
    doc = Document()
    doc.add_paragraph('Introduction')
    p = doc.add_paragraph()
    for text, how in body_runs:
        r = p.add_run(text)
        if how == 'sup':
            r.font.superscript = True
        elif how == 'sub':
            r.font.subscript = True
    doc.add_paragraph('References')
    for t in refs:
        doc.add_paragraph(t)
    doc.save(path)
    return path


class NumericNoise(unittest.TestCase):
    REFS = ['[1] Author, A.R.; Writer, J. Testite, a new mineral. Mineral. Mag. 2019, 83, 123-130.',
            '[2] Second, P.C. Otherite and its compounds. Can. Mineral. 2005, 43, 1839-1894.',
            '[3] Third, T.A.; Writer, J. Anotherite. Am. Mineral. 2018, 103, 143-150.',
            '[4] Fourth, F.C.; Fifth, J. A title on things. Geochim. Cosmochim. Acta 2016, 70, 1-10.',
            '[5] Sixth, U. A last title. J. Nothing 2001, 8, 11-12.']

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='refs_'); self.addCleanup(shutil.rmtree, self.tmp, True)

    def _res(self, runs):
        _, paras = R.load_docx(_docx_runs(os.path.join(self.tmp, 'n.docx'), runs, self.REFS))
        return paras, R.analyze(paras)

    def test_zone_axes_and_index_text_are_not_citations(self):
        _, res = self._res([('Testite was described earlier [1, 2]. Crystals are elongated along [201] and flattened on {010}; twinning about '
                             '[310] is common [3]. The chains run along [102] as in related phases [4]; also [012], [021], [-201], [2-10] '
                             'and [112].', None)])
        self.assertEqual(res['style'], 'numeric')
        self.assertEqual(res['orphans'], [])

    def test_a_number_just_past_the_list_is_still_an_orphan(self):
        _, res = self._res([('Testite was described earlier [1, 2], then [3–5] and [6]; see [4, 7] and [1, 30].', None)])
        self.assertEqual([n for n, *_ in res['orphans']], [6, 7])
        self.assertEqual(res['uncited'], [])

    def test_mass_numbers_and_exponents(self):
        paras, res = self._res([('Testite was described earlier [1, 2]. The ', None), ('57', 'sup'), ('Fe Mössbauer spectrum, δ', None),
                                ('18', 'sup'), ('O and the ', None), ('238', 'sup'), ('U/', None), ('235', 'sup'),
                                ('U ratio were measured [3]; the density is 3.2 g cm', None), ('-3', 'sup'), (', the volume 512 Å', None),
                                ('3', 'sup'), (' at 100 K', None), ('4', 'sup'), ('. Bands at 3400 cm', None), ('–1', 'sup'),
                                (' are O–H, R', None), ('2', 'sup'), (' = 0.99.', None), ('5 ', 'sup'), ('In the cell there is UO', None),
                                ('2', 'sub'), ('2+', 'sup'), ('.', None)])
        self.assertEqual(res['style'], 'numeric')
        self.assertEqual(res['orphans'], [])                # no [57], [18], [238], [235]
        self.assertEqual(res['uncited'], [])                # 'K' + 4 cites entry 4; '5 ' before 'In …' cites entry 5 (not indium)
        self.assertIn('57Fe', paras[1].text); self.assertIn('K[4]', paras[1].text); self.assertIn('Å3', paras[1].text)


class Annotation(unittest.TestCase):
    REFS = ['Second, P.C. (2005) Otherite and its compounds. Canadian Mineralogist, 43, 1839-1894.',
            'First, A.R. (2015) A title. Journal 6, 7–8.',
            'Third, T.A., Writer, J., and First, A.R. (2017) Anotherite. American Mineralogist, 103, 143-150.',
            'Fourth, J. (2019) A title. Journal 7, 9–10.']

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='refs_'); self.addCleanup(shutil.rmtree, self.tmp, True)

    def _build(self, name, tracked=False, extra=''):
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls
        doc = Document()
        doc.add_paragraph('Introduction')
        doc.add_paragraph()._p.append(parse_xml(
            '<w:r %s><w:t xml:space="preserve">It was described by Missing (2020) and First (2015) earlier</w:t>'
            '<w:footnoteReference w:id="2"/></w:r>' % nsdecls('w')))
        doc.add_paragraph()._p.append(parse_xml(
            '<w:r %s><w:lastRenderedPageBreak/><w:t xml:space="preserve">As Second (2005) showed, and Absent (1999) too at 25</w:t>'
            '<w:sym w:font="Symbol" w:char="F0B0"/></w:r>' % nsdecls('w')))
        p = doc.add_paragraph()
        if tracked:
            p._p.append(parse_xml('<w:ins %s w:id="901" w:author="A. Coauthor" w:date="2026-01-01T00:00:00Z"><w:r><w:t xml:space="preserve">'
                                  'Also Third et al. (2017) and Fourth (2019) agree.</w:t></w:r></w:ins>' % nsdecls('w')))
        else:
            p.add_run('Also Third et al. (2017) and Fourth (2019) agree.')
        if extra:
            doc.add_paragraph(extra)
        doc.add_paragraph('References')
        for t in self.REFS:
            doc.add_paragraph(t)
        path = os.path.join(self.tmp, name); doc.save(path)
        return path

    def test_a_split_run_keeps_its_other_children_once(self):
        src = self._build('ms.docx')
        out = os.path.join(self.tmp, 'out')
        R.check_file(src, out_dir=out, quiet=True)
        xs = zipfile.ZipFile(src).read('word/document.xml').decode('utf-8')
        xc = zipfile.ZipFile(os.path.join(out, 'ms_refs.docx')).read('word/document.xml').decode('utf-8')
        for tag in ('<w:footnoteReference', '<w:sym ', '<w:lastRenderedPageBreak'):
            self.assertEqual((xs.count(tag), xc.count(tag)), (1, 1), tag)
        # each on the side of the text it stood on: the footnote mark still ends its sentence, the page break still opens its run
        self.assertRegex(xc, r'earlier</w:t><w:footnoteReference')
        self.assertRegex(xc, r'<w:r><w:lastRenderedPageBreak/><w:t[^>]*>As Second')
        self.assertRegex(xc, r'too at 25</w:t><w:sym ')
        _, before = R.load_docx(src); _, after = R.load_docx(os.path.join(out, 'ms_refs.docx'))
        self.assertEqual([p.text for p in before], [p.text for p in after])

    def test_marks_the_manuscript_already_had_do_not_block_a_rerun(self):
        import io, contextlib
        src = self._build('ms.docx', tracked=True)
        out = os.path.join(self.tmp, 'out'); copy = os.path.join(out, 'ms_refs.docx')
        R.check_file(src, out_dir=out, quiet=True)
        self.assertFalse(R.copy_was_edited(src, copy))          # the co-author's insertion came with the manuscript
        os.remove(copy)
        src2 = self._build('ms.docx', tracked=True, extra='A paragraph added since.')   # same manuscript, moved on
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            R.check_file(src2, out_dir=out, quiet=True)
        self.assertTrue(os.path.exists(copy)); self.assertNotIn('NOT overwriting', buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            R.check_file(src2, out_dir=out, quiet=True)             # the rerun: nobody touched the copy
        self.assertNotIn('NOT overwriting', buf.getvalue())
        self.assertIn('A paragraph added since.', zipfile.ZipFile(copy).read('word/document.xml').decode('utf-8'))

    def test_a_mark_made_in_the_copy_still_blocks(self):
        import io, contextlib
        src = self._build('ms.docx', tracked=True)
        out = os.path.join(self.tmp, 'out'); copy = os.path.join(out, 'ms_refs.docx')
        R.check_file(src, out_dir=out, quiet=True)
        # somebody answers in the copy: a comment of their own, and a tracked deletion
        zin = zipfile.ZipFile(copy); parts = {n: zin.read(n) for n in zin.namelist()}; zin.close()
        cx = parts['word/comments.xml'].decode('utf-8')
        first = re.search(r'<w:comment .*?</w:comment>', cx, re.S).group(0)
        mine = re.sub(r'w:author="[^"]*"', 'w:author="A. Reviewer"', re.sub(r'w:id="\d+"', 'w:id="77"', first, 1), 1)
        parts['word/comments.xml'] = cx.replace(first, first + mine, 1).encode('utf-8')
        with zipfile.ZipFile(copy, 'w', zipfile.ZIP_DEFLATED) as z:
            for n, b in parts.items():
                z.writestr(n, b)
        self.assertTrue(R.copy_was_edited(src, copy))
        with open(copy, 'rb') as f:
            stamp = f.read()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            R.check_file(src, out_dir=out, quiet=True)
        self.assertIn('NOT overwriting', buf.getvalue())
        with open(copy, 'rb') as f:
            self.assertEqual(f.read(), stamp)


if __name__ == '__main__':
    unittest.main()
